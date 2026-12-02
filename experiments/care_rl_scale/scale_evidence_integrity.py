"""Task 1: Scale Evidence Integrity Audit, PeakRSS Fix Verification & Equal-Budget Ablation.

Covers every item required by Research Brain Task 1 (`IF-CARE-RL-PHYSICAL-SCALE-01`):
  1. Freeze `IF-CARL-RECOVERY-WINDOW-SCALE-01` outputs into `out/care_rl_scale/recovery_window_scale_manifest.json`.
  2. Verify Windows 64-bit PeakRSS measurement (`get_peak_rss_mb() > 0`).
  3. Scale A Integrity Audit on `ScaleA_Warehouse_80x60`:
     - PIBT anomaly attribution: rack-blind `PIBT_Light_L1` vs obstacle-aware `PIBT_BFS` (N=100..1000).
     - Equal-budget (`max_expansions=3500`, matched horizon) ablation separating planner backend (`CA*`,
       `CPS_AStar`, `SIPP_Slot`) from localized `PartialCone` scope (`r_lim=0` vs `r_lim=1`) at N=300, 500, 1000.
     - Original Paper protocol alignment check (`Official_Map_B`, `Official_Map_C` vs `ScaleA_Warehouse_80x60`).
  4. Scale B single-process vs multi-process overhead benchmark (`N=8, 16, 32, 64`).
"""

from __future__ import annotations

from collections import deque
from concurrent.futures import ProcessPoolExecutor, as_completed
import hashlib
import json
import pathlib
import random
import sys
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.planners.rust_spacetime_astar import RustSlotField, RustSpaceTimeAStarPlanner
from amr_sched.reservation import Interval
from amr_sched.rust_reservation import RustReservationTable
from experiments.care_rl_scale import CARE_OUT_DIR, assert_care_non_blind, get_peak_rss_mb
from experiments.carl_decision_value import CARL_OUT_DIR
from experiments.carl_decision_value.unseen_topologies import (
    build_scale_a_warehouse_80x60,
)
from experiments.cpsa_scientific_attribution.foundation_manifest import verify_manifest_unchanged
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


def _pct_local(vals: list[float], q: float) -> float:
    if not vals:
        return 0.0
    s = sorted(float(v) for v in vals)
    idx = min(len(s) - 1, max(0, int(round(float(q) * (len(s) - 1)))))
    return round(float(s[idx]), 2)


def _sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def freeze_recovery_window_scale_manifest() -> dict[str, Any]:
    """Seal SHA-256 digests of `IF-CARL-RECOVERY-WINDOW-SCALE-01` outputs before CARE mutations."""
    CARE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    ok_task0, drifted_task0 = verify_manifest_unchanged()
    targets = [
        "s1_s3_evidence_manifest.json",
        "keep_failure_attribution.json",
        "keep_failure_attribution.md",
        "action_recovery_window_report.json",
        "action_recovery_window_report.md",
        "minimal_recovery_comparison.json",
        "minimal_recovery_comparison.md",
        "future_work_unseen_audit.json",
        "future_work_unseen_audit.md",
        "gate_explore_pilots_report.json",
        "gate_explore_pilots_report.md",
        "dual_track_scalability_report.json",
        "dual_track_scalability_report.md",
        "recovery_window_scale_verdict.json",
        "recovery_window_scale_verdict.md",
    ]
    hashes = {name: _sha256(CARL_OUT_DIR / name) for name in targets if (CARL_OUT_DIR / name).exists()}
    manifest = {
        "program": "IF-CARE-RL-PHYSICAL-SCALE-01",
        "task0_manifest_unchanged": bool(ok_task0),
        "task0_drifted": list(drifted_task0),
        "sealed_recovery_window_scale_files": hashes,
    }
    (CARE_OUT_DIR / "recovery_window_scale_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def _grid_l1(nid_a: str, nid_b: str) -> float:
    ax, ay = GridMapSpec.parse_cell_id(nid_a)
    bx, by = GridMapSpec.parse_cell_id(nid_b)
    return float(abs(ax - bx) + abs(ay - by))


class _GridBFSCache:
    """Fast flat-index BFS obstacle-aware shortest-path distance table for MAPF heuristics."""

    def __init__(self, grid: GridMapSpec) -> None:
        net = grid.network
        self.nids: list[str] = sorted(net.nodes.keys())
        self.nid_to_idx: dict[str, int] = {nid: i for i, nid in enumerate(self.nids)}
        self.adj: list[list[int]] = [
            [self.nid_to_idx[e.dst] for e in net.out_edges(nid)]
            for nid in self.nids
        ]
        self.n_nodes = len(self.nids)
        self._cache: dict[int, list[int]] = {}

    def _compute_dist(self, goal_idx: int) -> list[int]:
        inf = 10**6
        dist = [inf] * self.n_nodes
        dist[goal_idx] = 0
        q: deque[int] = deque([goal_idx])
        adj = self.adj
        while q:
            u = q.popleft()
            nd = dist[u] + 1
            for v in adj[u]:
                if nd < dist[v]:
                    dist[v] = nd
                    q.append(v)
        return dist

    def distance(self, src_nid: str, goal_nid: str) -> float:
        gi = self.nid_to_idx[goal_nid]
        dtab = self._cache.get(gi)
        if dtab is None:
            dtab = self._compute_dist(gi)
            self._cache[gi] = dtab
        return float(dtab[self.nid_to_idx[src_nid]])


def _run_pibt_step_variant(
    agv_ids: list[str],
    pos: dict[str, str],
    goal_map: dict[str, str],
    grid: GridMapSpec,
    priorities: list[str],
    rng: random.Random,
    bfs_cache: _GridBFSCache | None,
) -> dict[str, str]:
    """Single-step PIBT with toggleable L1 (rack-blind) vs exact BFS obstacle-aware distance."""
    net = grid.network
    occupied_cur = {pos[a]: a for a in agv_ids}
    reserved_nxt: dict[str, str] = {}
    decided: dict[str, str] = {}

    def _h(nb: str, gl: str) -> float:
        return bfs_cache.distance(nb, gl) if bfs_cache is not None else _grid_l1(nb, gl)

    def _pibt(aid: str, blocked_from: str | None) -> bool:
        cur_n = pos[aid]
        gl = goal_map.get(aid, cur_n)
        cands = [e.dst for e in net.out_edges(cur_n)]
        cands.append(cur_n)
        cands.sort(key=lambda nb: (_h(nb, gl) + (0.05 if nb == cur_n else 0.0), rng.random()))
        for nxt in cands:
            if nxt in reserved_nxt:
                continue
            if blocked_from is not None and nxt == blocked_from:
                continue
            occ = occupied_cur.get(nxt)
            if occ is not None and occ != aid and decided.get(occ) == cur_n:
                continue
            reserved_nxt[nxt] = aid
            decided[aid] = nxt
            if occ is not None and occ != aid and occ not in decided:
                if not _pibt(occ, cur_n):
                    reserved_nxt.pop(nxt, None)
                    decided.pop(aid, None)
                    continue
            return True
        return False

    for a in priorities:
        if a not in decided:
            if not _pibt(a, None):
                decided[a] = pos[a]
                reserved_nxt[pos[a]] = a
    return decided


def _run_pibt_audit_worker(args: tuple[str, int, int, int]) -> dict[str, Any]:
    variant, n_agvs, horizon, sd = args
    sd = assert_care_non_blind(sd)
    grid = build_scale_a_warehouse_80x60()
    init_pos, reqs = generate_lifelong_requests(grid, n_agvs, n_requests=n_agvs * 12, seed=sd)
    use_bfs = (variant == "PIBT_BFS")
    bfs_cache = _GridBFSCache(grid) if use_bfs else None

    t0 = time.perf_counter()
    c0 = time.process_time()
    agv_ids = sorted(init_pos.keys())
    pos = dict(init_pos)
    phase = {a: "idle" for a in agv_ids}
    cur_req: dict[str, tuple[str, str, str, int] | None] = {a: None for a in agv_ids}
    traces: dict[str, dict[int, str]] = {a: {0: pos[a]} for a in agv_ids}
    task_q: deque[tuple[str, str, str]] = deque(reqs)
    rng = random.Random(sd + (777 if use_bfs else 17))
    completed = 0
    stall_steps = 0
    step_lats: list[float] = []

    for t in range(horizon):
        ts0 = time.perf_counter()
        gmap: dict[str, str] = {}
        for aid in agv_ids:
            if phase[aid] == "idle" and task_q:
                rq_id, pu, do = task_q.popleft()
                cur_req[aid] = (rq_id, pu, do, t)
                if pos[aid] == pu:
                    phase[aid] = "to_dropoff"
                    gmap[aid] = do
                else:
                    phase[aid] = "to_pickup"
                    gmap[aid] = pu
            elif cur_req[aid] is not None:
                gmap[aid] = cur_req[aid][1] if phase[aid] == "to_pickup" else cur_req[aid][2]
            else:
                gmap[aid] = pos[aid]

        if t + 1 < horizon:
            prio = sorted(agv_ids, key=lambda a: (0 if cur_req[a] is not None else 1, cur_req[a][3] if cur_req[a] else 999999, a))
            nxt_map = _run_pibt_step_variant(agv_ids, pos, gmap, grid, prio, rng, bfs_cache)
            for aid in agv_ids:
                nxt = nxt_map.get(aid, pos[aid])
                if cur_req[aid] is not None and nxt == pos[aid]:
                    stall_steps += 1
                pos[aid] = nxt
                traces[aid][t + 1] = nxt
                req = cur_req[aid]
                if req is not None:
                    if phase[aid] == "to_pickup" and nxt == req[1]:
                        phase[aid] = "to_dropoff"
                    elif phase[aid] == "to_dropoff" and nxt == req[2]:
                        completed += 1
                        phase[aid] = "idle"
                        cur_req[aid] = None
        step_lats.append((time.perf_counter() - ts0) * 1000.0)

    wall_s = time.perf_counter() - t0
    cpu_s = time.process_time() - c0
    safe_ok, _ = verify_mapf_trace_safety(grid.network, traces)
    return {
        "variant": variant,
        "n_agvs": n_agvs,
        "horizon": horizon,
        "seed": sd,
        "completed_tasks": completed,
        "throughput": round(float(completed) / max(1, horizon), 4),
        "stall_rate_pct": round(100.0 * stall_steps / max(1, n_agvs * horizon), 2),
        "zero_conflicts": bool(safe_ok),
        "step_p95_ms": _pct_local(step_lats, 0.95),
        "wall_s": round(wall_s, 2),
        "cpu_s": round(cpu_s, 2),
        "peak_rss_mb": get_peak_rss_mb(),
    }


def _build_grid_by_name(map_name: str) -> GridMapSpec:
    if map_name == "ScaleA_Warehouse_80x60":
        return build_scale_a_warehouse_80x60()
    if map_name == "Official_Map_B":
        return build_official_trc_map("B")
    if map_name == "Official_Map_C":
        return build_official_trc_map("C")
    raise ValueError(map_name)


def _run_rust_equal_budget_worker(args: tuple[str, str, int, int, int, int, int, int]) -> dict[str, Any]:
    """Run controlled equal-budget Rust MAPD benchmark separating backend vs `PartialCone` scope."""
    label, map_name, n_agvs, horizon, max_exp, r_lim, use_sipp_int, sd = args
    sd = assert_care_non_blind(sd)
    use_sipp = bool(use_sipp_int)
    is_ca = label.startswith("Rust_CA_Star")
    grid = _build_grid_by_name(map_name)
    init_pos, reqs = generate_lifelong_requests(grid, n_agvs, n_requests=max(n_agvs * 8, 600), seed=sd)

    t0 = time.perf_counter()
    c0 = time.process_time()
    agv_ids = sorted(init_pos.keys())
    pos = dict(init_pos)
    phase = {a: "idle" for a in agv_ids}
    cur_req: dict[str, tuple[str, str, str, int] | None] = {a: None for a in agv_ids}
    traces: dict[str, dict[int, str]] = {a: {0: pos[a]} for a in agv_ids}
    task_q: deque[tuple[str, str, str]] = deque(reqs)

    planner = RustSpaceTimeAStarPlanner(max_speed=1.0, dt=1.0, max_expansions=max_exp, use_sipp=use_sipp)
    res_table = RustReservationTable.fast()
    plan_h = int(horizon) + 220
    rust_field: RustSlotField = planner.create_slot_field(
        grid.network,
        spatial_radius_L=0,
        temporal_radius_T=0,
        slot_delta=3,
        max_track_horizon=plan_h + 10,
        t_start=0,
        time_aware=True,
    )
    plan_steps: dict[str, dict[int, str]] = {a: {0: pos[a]} for a in agv_ids}
    plan_end_t: dict[str, int] = {a: 0 for a in agv_ids}
    for aid in agv_ids:
        res_table.reserve_node(pos[aid], Interval(0, plan_h), aid)

    completed = 0
    stall_steps = 0
    plan_calls = 0
    cone_triggers = 0
    cone_successes = 0
    total_expansions = 0
    step_lats: list[float] = []

    for t in range(horizon):
        ts0 = time.perf_counter()
        if t > 0 and (t % 25 == 0):
            res_table.purge_before(t)
        if t > 0:
            for aid in agv_ids:
                nxt = plan_steps[aid].get(t, pos[aid])
                if cur_req[aid] is not None and nxt == pos[aid]:
                    stall_steps += 1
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
            for aid, _ in need_plan:
                res_table.release_all(aid)
                res_table.reserve_node(pos[aid], Interval(t, min(plan_h, t + 1)), aid)
                rust_field.remove_agv(aid)
            goal_map = dict(need_plan)
            pq_aids: deque[str] = deque(sorted(
                goal_map.keys(),
                key=lambda a: (
                    _grid_l1(pos[a], goal_map[a])
                    - 0.25 * (t - cur_req[a][3] if cur_req[a] else 0)
                    - (0.0 if is_ca else 3.0 * rust_field.slot_Phi(pos[a], t)),
                    a,
                ),
            ))
            uncommitted: dict[str, list[tuple[str, int]]] = {}
            retries: dict[str, int] = {a: 0 for a in goal_map}
            leg_h = min(plan_h, t + 180)

            while pq_aids:
                aid = pq_aids.popleft()
                gl = goal_map[aid]
                res_table.release_all(aid)
                res_table.reserve_node(pos[aid], Interval(t, min(plan_h, t + 1)), aid)
                p1, hits1 = planner.plan_leg(
                    grid.network,
                    pos[aid],
                    gl,
                    t,
                    res_table,
                    rust_field,
                    aid,
                    leg_h,
                    goal_park_steps=2,
                    alpha=1.0,
                    beta=(0.0 if use_sipp else 0.5),
                    gamma=(0.0 if is_ca else 2.5),
                    collect_blockers=(not is_ca),
                )
                plan_calls += 1
                total_expansions += int(getattr(planner, "last_expansions", 0))
                if p1 is not None:
                    pts1 = expand_planned_to_step_positions(pos[aid], t, p1)
                    pe1 = min(plan_h, pts1[-1][1] + 2)
                    planner.reserve_step_points_indexed(grid.network, res_table, aid, pts1, park_until=pe1)
                    for ns, ss in pts1:
                        plan_steps[aid][ss] = ns
                    plan_end_t[aid] = pts1[-1][1]
                    uncommitted[aid] = pts1
                    rust_field.add_agv_path(aid, pts1, horizon=plan_h)
                    continue

                if retries[aid] < r_lim and uncommitted:
                    cone_triggers += 1
                    cands_b = {ow: int(cnt) for ow, cnt in hits1.items() if ow in uncommitted and ow != aid}
                    if cands_b:
                        bj = max(cands_b, key=lambda j: (cands_b[j], -len(uncommitted[j]), j))
                        saved_j = uncommitted.pop(bj)
                        res_table.release_all(bj)
                        res_table.reserve_node(pos[bj], Interval(t, min(plan_h, t + 1)), bj)
                        rust_field.remove_agv(bj)
                        retries[aid] += 1
                        p2, _ = planner.plan_leg(
                            grid.network,
                            pos[aid],
                            gl,
                            t,
                            res_table,
                            rust_field,
                            aid,
                            leg_h,
                            goal_park_steps=2,
                            alpha=1.0,
                            beta=(0.0 if use_sipp else 0.5),
                            gamma=2.5,
                            collect_blockers=False,
                        )
                        plan_calls += 1
                        total_expansions += int(getattr(planner, "last_expansions", 0))
                        if p2 is not None:
                            cone_successes += 1
                            pts2 = expand_planned_to_step_positions(pos[aid], t, p2)
                            pe2 = min(plan_h, pts2[-1][1] + 2)
                            planner.reserve_step_points_indexed(grid.network, res_table, aid, pts2, park_until=pe2)
                            for ns, ss in pts2:
                                plan_steps[aid][ss] = ns
                            plan_end_t[aid] = pts2[-1][1]
                            uncommitted[aid] = pts2
                            rust_field.add_agv_path(aid, pts2, horizon=plan_h)
                            pq_aids.append(bj)
                            continue
                        planner.reserve_step_points_indexed(
                            grid.network, res_table, bj, saved_j, park_until=min(plan_h, saved_j[-1][1] + 2),
                        )
                        rust_field.add_agv_path(bj, saved_j, horizon=plan_h)
                        uncommitted[bj] = saved_j

                _rust_hold_or_evade(aid, pos[aid], t, plan_h, res_table, grid.network, plan_steps, plan_end_t)

        if t + 1 < horizon:
            enforce_step_mutex_and_sync(agv_ids, pos, grid.network, res_table, plan_steps, plan_end_t, t, plan_h)
        step_lats.append((time.perf_counter() - ts0) * 1000.0)

    wall_s = time.perf_counter() - t0
    cpu_s = time.process_time() - c0
    safe_ok, _ = verify_mapf_trace_safety(grid.network, traces)
    return {
        "label": label,
        "map_name": map_name,
        "n_agvs": n_agvs,
        "horizon": horizon,
        "max_expansions": max_exp,
        "r_lim": r_lim,
        "use_sipp": use_sipp,
        "seed": sd,
        "completed_tasks": completed,
        "throughput": round(float(completed) / max(1, horizon), 4),
        "stall_rate_pct": round(100.0 * stall_steps / max(1, n_agvs * horizon), 2),
        "zero_conflicts": bool(safe_ok),
        "plan_calls": plan_calls,
        "total_expansions": total_expansions,
        "mean_expansions_per_call": round(float(total_expansions) / max(1, plan_calls), 1),
        "cone_triggers": cone_triggers,
        "cone_successes": cone_successes,
        "step_p95_ms": _pct_local(step_lats, 0.95),
        "step_p99_ms": _pct_local(step_lats, 0.99),
        "wall_s": round(wall_s, 2),
        "cpu_s": round(cpu_s, 2),
        "peak_rss_mb": get_peak_rss_mb(),
    }


def _scale_b_timing_worker(args: tuple[str, int, float, int]) -> dict[str, Any]:
    from experiments.carl_decision_value.minimal_recovery_learning import Task3RecoverySim
    from experiments.carl_decision_value.unseen_topologies import build_scale_b_continuous_map

    pol, n_robots, hz, sd = args
    sd = assert_care_non_blind(sd)
    mp = build_scale_b_continuous_map(n_robots)
    n_tasks = max(12, n_robots * 2)
    t0 = time.perf_counter()
    c0 = time.process_time()
    sim = Task3RecoverySim(
        mp,
        pol,
        bundle=None,
        n_robots=n_robots,
        n_tasks=n_tasks,
        horizon_s=hz,
        seed=sd,
        disturb_slow_prob=0.16,
        obs_noise_pos_m=0.06,
        reservation_lag_s=0.4,
        robust_safety=True,
    )
    res = sim.run_episode(sim.build_controller(), controller_name=f"ScaleBTiming_{pol}_{n_robots}")
    wall_s = time.perf_counter() - t0
    cpu_s = time.process_time() - c0
    min_cl = min(sim._min_clear_samples) if getattr(sim, "_min_clear_samples", None) else res.mean_min_clear_m
    return {
        "policy": pol,
        "n_robots": n_robots,
        "horizon_s": hz,
        "seed": sd,
        "completed_tasks": int(res.completed_tasks),
        "total_tasks": n_tasks,
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "zero_collisions": bool(res.zero_collisions),
        "min_clearance_m": round(float(min_cl), 4),
        "wall_s": round(wall_s, 2),
        "cpu_s": round(cpu_s, 2),
        "real_time_mult": round(hz / max(0.01, wall_s), 3),
        "peak_rss_mb": get_peak_rss_mb(),
    }


def main() -> None:
    CARE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()

    # 1. Freeze IF-CARL-RECOVERY-WINDOW-SCALE-01 manifest + check PeakRSS fix
    print("=== [Task 1.1] Freezing Previous Artifacts & Auditing PeakRSS ===", flush=True)
    manifest = freeze_recovery_window_scale_manifest()
    main_rss_mb = get_peak_rss_mb()
    print(f"  Task0 intact={manifest['task0_manifest_unchanged']} | Frozen files={len(manifest['sealed_recovery_window_scale_files'])} | Main PeakRSS={main_rss_mb:.1f} MB", flush=True)

    # 2. PIBT Anomaly Attribution (L1 rack-blind vs BFS obstacle-aware)
    print("=== [Task 1.2] PIBT Anomaly Audit (`PIBT_Light_L1` vs `PIBT_BFS`, 500 steps) ===", flush=True)
    pibt_jobs = [
        (var, ag, 500, 6001)
        for ag in (100, 300, 500, 1000)
        for var in ("PIBT_Light_L1", "PIBT_BFS")
    ]
    pibt_rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=8) as pool:
        for f in as_completed([pool.submit(_run_pibt_audit_worker, j) for j in pibt_jobs]):
            pibt_rows.append(f.result())
    pibt_rows.sort(key=lambda r: (r["n_agvs"], r["variant"]))
    for r in pibt_rows:
        print(f"  [PIBT N={r['n_agvs']:4d}] {r['variant']:14s} completed={r['completed_tasks']:4d} thr={r['throughput']:.4f} stall={r['stall_rate_pct']:5.1f}% safe={r['zero_conflicts']} RSS={r['peak_rss_mb']:.1f}MB", flush=True)

    # 3. Equal-Budget Planner vs PartialCone Ablation on ScaleA_Warehouse_80x60 (N=300, 500, 1000)
    print("=== [Task 1.3] Equal-Budget Scale A Ablation (`max_expansions=3500`, `r_lim=0` vs `1`) ===", flush=True)
    eq_configs = [
        ("Rust_CA_Star_Eq3500", "ScaleA_Warehouse_80x60", 3500, 0, 0),
        ("Rust_CPS_AStar_Scope0_Eq3500", "ScaleA_Warehouse_80x60", 3500, 0, 0),
        ("Rust_CPS_AStar_Cone1_Eq3500", "ScaleA_Warehouse_80x60", 3500, 1, 0),
        ("Rust_SIPP_Slot_Scope0_Eq3500", "ScaleA_Warehouse_80x60", 3500, 0, 1),
        ("Rust_SIPP_PartialCone_Eq3500", "ScaleA_Warehouse_80x60", 3500, 1, 1),
    ]
    eq_jobs = [
        (lbl, mname, ag, 500, mexp, rlim, usipp, 6001)
        for ag in (1000, 500, 300)
        for lbl, mname, mexp, rlim, usipp in eq_configs
    ]
    # Also run Original Paper Map B & Map C alignment (500-step lifelong, matched fleet scales)
    paper_jobs = [
        ("Rust_CPS_AStar_Cone1_Eq3500", "Official_Map_B", 80, 500, 3500, 1, 0, 6001),
        ("Rust_SIPP_Slot_Scope0_Eq3500", "Official_Map_B", 80, 500, 3500, 0, 1, 6001),
        ("Rust_SIPP_PartialCone_Eq3500", "Official_Map_B", 80, 500, 3500, 1, 1, 6001),
        ("Rust_CPS_AStar_Cone1_Eq3500", "Official_Map_C", 60, 500, 3500, 1, 0, 6001),
        ("Rust_SIPP_Slot_Scope0_Eq3500", "Official_Map_C", 60, 500, 3500, 0, 1, 6001),
        ("Rust_SIPP_PartialCone_Eq3500", "Official_Map_C", 60, 500, 3500, 1, 1, 6001),
    ]
    eq_rows: list[dict[str, Any]] = []
    paper_rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=8) as pool:
        f_eq = {pool.submit(_run_rust_equal_budget_worker, j): "eq" for j in eq_jobs}
        f_pap = {pool.submit(_run_rust_equal_budget_worker, j): "pap" for j in paper_jobs}
        for f in as_completed(list(f_eq.keys()) + list(f_pap.keys())):
            res = f.result()
            print(
                f"    -> done {res['map_name']} N={res['n_agvs']} {res['label']}: comp={res['completed_tasks']} cpu={res['cpu_s']:.1f}s wall={res['wall_s']:.1f}s RSS={res['peak_rss_mb']:.1f}MB",
                flush=True,
            )
            if f in f_eq:
                eq_rows.append(res)
            else:
                paper_rows.append(res)
    eq_rows.sort(key=lambda r: (r["n_agvs"], r["label"]))
    paper_rows.sort(key=lambda r: (r["map_name"], r["label"]))
    for r in eq_rows:
        print(
            f"  [Eq3500 N={r['n_agvs']:4d}] {r['label']:30s} comp={r['completed_tasks']:4d} thr={r['throughput']:.4f} "
            f"exp/call={r['mean_expansions_per_call']:6.1f} cone={r['cone_successes']}/{r['cone_triggers']} "
            f"P95={r['step_p95_ms']:6.1f}ms cpu={r['cpu_s']:5.1f}s RSS={r['peak_rss_mb']:.1f}MB",
            flush=True,
        )

    # 4. Scale B Timing Parity: Sequential Single-Process vs Multi-Process Pool Overhead (40s horizon)
    print("=== [Task 1.4] Scale B Single- vs Multi-Process Overhead (`horizon=40s`, N=8..64) ===", flush=True)
    sb_jobs = [("Causal_Proactive_P31_Det", nr, 40.0, 6001) for nr in (8, 16, 32, 64)]
    t_seq0 = time.perf_counter()
    sb_seq_rows = [_scale_b_timing_worker(j) for j in sb_jobs]
    seq_total_wall = time.perf_counter() - t_seq0

    t_par0 = time.perf_counter()
    sb_par_rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=4) as pool:
        for f in as_completed([pool.submit(_scale_b_timing_worker, j) for j in sb_jobs]):
            sb_par_rows.append(f.result())
    par_total_wall = time.perf_counter() - t_par0
    sb_par_rows.sort(key=lambda r: r["n_robots"])
    print(f"  [Scale B 40s N=8..64] Sequential batch wall={seq_total_wall:.2f}s vs 4-worker Pool batch wall={par_total_wall:.2f}s", flush=True)

    payload = {
        "wall_s": round(time.perf_counter() - t_all, 2),
        "main_peak_rss_mb": main_rss_mb,
        "manifest": manifest,
        "pibt_anomaly_audit": pibt_rows,
        "scale_a_equal_budget_ablation": eq_rows,
        "official_map_alignment": paper_rows,
        "scale_b_timing_audit": {
            "horizon_s": 40.0,
            "sequential_batch_wall_s": round(seq_total_wall, 2),
            "parallel_pool_batch_wall_s": round(par_total_wall, 2),
            "seq_rows": sb_seq_rows,
            "par_rows": sb_par_rows,
        },
    }
    (CARE_OUT_DIR / "scale_evidence_integrity_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 1: Scale Evidence Integrity Audit & Equal-Budget Ablation",
        "",
        f"> Manifest intact (`Task0={manifest['task0_manifest_unchanged']}`, `RW_Scale_Files={len(manifest['sealed_recovery_window_scale_files'])}`) · Main PeakRSS=`{main_rss_mb:.1f} MB` · 总耗时 `{payload['wall_s']:.1f} s`",
        "",
        "## 一、PIBT `56`-Task 异常归因（`PIBT_Light_L1` vs `PIBT_BFS`，`ScaleA_Warehouse_80x60` 500 步）",
        "| AGVs | 变体 | 完单数 | 吞吐率 (req/step) | 停滞率% | P95 (ms) | CPU (s) | PeakRSS | ZeroConf |",
        "|---:|---|---:|---:|---:|---:|---:|---:|:---:|",
    ]
    for r in pibt_rows:
        md.append(
            f"| {r['n_agvs']} | `{r['variant']}` | **{r['completed_tasks']}** | {r['throughput']:.4f} | "
            f"{r['stall_rate_pct']:.1f}% | {r['step_p95_ms']:.2f} | {r['cpu_s']:.2f} | {r['peak_rss_mb']:.1f}MB | `{r['zero_conflicts']}` |"
        )
    md.extend([
        "",
        "## 二、Scale A 等预算消融（`max_expansions=3500` 对齐，`r_lim=0` vs `r_lim=1`）",
        "| AGVs | 算法 | `r_lim` | 完单数 | 吞吐率 | 平均扩展/次 | Cone 成功/触发 | 单步 P95/P99 (ms) | CPU (s) | PeakRSS | ZeroConf |",
        "|---:|---|---:|---:|---:|---:|---|---:|---:|---:|:---:|",
    ])
    for r in eq_rows:
        md.append(
            f"| {r['n_agvs']} | `{r['label']}` | {r['r_lim']} | **{r['completed_tasks']}** | {r['throughput']:.4f} | "
            f"{r['mean_expansions_per_call']:.1f} | {r['cone_successes']}/{r['cone_triggers']} | "
            f"{r['step_p95_ms']:.1f} / {r['step_p99_ms']:.1f} | {r['cpu_s']:.1f} | {r['peak_rss_mb']:.1f}MB | `{r['zero_conflicts']}` |"
        )
    md.extend([
        "",
        "## 三、原论文地图协议对齐（`Official_Map_B N=80` / `Official_Map_C N=60`，500 步）",
        "| 地图 | AGVs | 算法 | 完单数 | 吞吐率 | P95 (ms) | CPU (s) | PeakRSS | ZeroConf |",
        "|---|---:|---|---:|---:|---:|---:|---:|:---:|",
    ])
    for r in paper_rows:
        md.append(
            f"| `{r['map_name']}` | {r['n_agvs']} | `{r['label']}` | {r['completed_tasks']} | {r['throughput']:.4f} | "
            f"{r['step_p95_ms']:.2f} | {r['cpu_s']:.2f} | {r['peak_rss_mb']:.1f}MB | `{r['zero_conflicts']}` |"
        )
    md.extend([
        "",
        "## 四、Scale B 单进程 vs 多进程开销对比（`horizon=40s`，`Causal_Proactive_P31_Det`）",
        f"- 串行单进程跑完 `N=[8,16,32,64]` 总 Wall-Clock: **{seq_total_wall:.2f} s**",
        f"- 4 Worker 并行池跑完 `N=[8,16,32,64]` 总 Wall-Clock: **{par_total_wall:.2f} s**",
        "",
        "| AMRs | 单进程 Wall (s) | 并行 Worker Wall (s) | 完工率 | 实测实时倍率 (单进程) | PeakRSS | ZeroCol |",
        "|---:|---:|---:|---:|---:|---:|:---:|",
    ])
    for sr, pr in zip(sb_seq_rows, sb_par_rows):
        md.append(
            f"| {sr['n_robots']} | {sr['wall_s']:.2f} | {pr['wall_s']:.2f} | {100*sr['comp_rate']:.1f}% | "
            f"{sr['real_time_mult']:.2f}x | {sr['peak_rss_mb']:.1f}MB | `{sr['zero_collisions']}` |"
        )
    (CARE_OUT_DIR / "scale_evidence_integrity_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 1 Integrity Audit -> {CARE_OUT_DIR / 'scale_evidence_integrity_report.md'}", flush=True)


if __name__ == "__main__":
    main()
