"""Task 5: Dual-Track Scalability Benchmarks (`Scale A`: 100-1000 Discrete vs `Scale B`: 8-100 Continuous Physics).

Strictly separates:
  - Scale A (Original Paper Discrete Parity, 500-step Lifelong MAPD):
      100, 200, 300, 500, 1000 AGVs comparing lightweight `PIBT_Light`, `Rust_CA_Star`,
      `Rust_CPS_AStar`, `Rust_CPS_PartialCone` (CVCR-IR localized repair), and `Rust_SIPP_Slot`.
  - Scale B (Full Continuous Physical Execution & Dynamic Recovery):
      8, 16, 32, 64, 100 AMRs with unrelaxed 1.20m x 0.90m capsules, M_sub=5 swept checks,
      and BrakingInvariantShield, gated cleanly on safety & compute limits, logging P95/P99
      event & macro-tick latency, 20ms/50ms deadline violation rates, CPU, RSS MB, & real-time ratio.
"""

from __future__ import annotations

from collections import deque
from concurrent.futures import ProcessPoolExecutor, as_completed
import ctypes
from ctypes import wintypes
import json
import math
import pathlib
import pickle
import random
import sys
import time
from typing import Any

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.planners.rust_spacetime_astar import RustSlotField, RustSpaceTimeAStarPlanner
from amr_sched.reservation import Interval
from amr_sched.rust_reservation import RustReservationTable
from experiments.carl_decision_value import CARL_OUT_DIR, assert_carl_non_blind
from experiments.carl_decision_value.action_recovery_window import (
    KeepProgressTracker,
    compute_action_recovery_windows,
)
from experiments.carl_decision_value.causal_features import extract_causal_feature_dict
from experiments.carl_decision_value.causal_integrity import _pct
from experiments.carl_decision_value.minimal_recovery_learning import Task3RecoverySim
from experiments.carl_decision_value.unseen_topologies import (
    build_scale_a_warehouse_80x60,
    build_scale_b_continuous_map,
)
from experiments.cpsa_scientific_attribution.recovery_headroom_audit import ACTIONS, apply_legal_recovery_action
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO
from experiments.track_r_cpsa.cpsa_pure_runner import (
    enforce_step_mutex_and_sync,
    expand_planned_to_step_positions,
    verify_mapf_trace_safety,
)
from experiments.track_r_cpsa.maps_and_workloads import GridMapSpec, generate_lifelong_requests
from experiments.track_r_cpsa.rust_sipp_accel import _reserve_rust_path, _rust_hold_or_evade


class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def _get_peak_rss_mb() -> float:
    """Measure process PeakWorkingSetSize on 64-bit Windows (or Unix fallback)."""
    try:
        pmc = _PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(_PROCESS_MEMORY_COUNTERS)
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        h = k32.GetCurrentProcess()
        fn = getattr(k32, "K32GetProcessMemoryInfo", None)
        if fn is None:
            fn = ctypes.windll.psapi.GetProcessMemoryInfo
        fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESS_MEMORY_COUNTERS), wintypes.DWORD]
        fn.restype = wintypes.BOOL
        if fn(h, ctypes.byref(pmc), pmc.cb):
            return round(float(pmc.PeakWorkingSetSize) / (1024.0 * 1024.0), 1)
    except Exception:
        pass
    try:
        import resource  # type: ignore
        return round(float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) / 1024.0, 1)
    except Exception:
        return 0.0


def _grid_l1(nid_a: str, nid_b: str) -> float:
    ax, ay = GridMapSpec.parse_cell_id(nid_a)
    bx, by = GridMapSpec.parse_cell_id(nid_b)
    return float(abs(ax - bx) + abs(ay - by))


# ---------------------------------------------------------------------------
# Scale A: Discrete 500-Step Lifelong Parity (PIBT, Rust CA*, Rust CPS-A*, Rust SIPP)
# ---------------------------------------------------------------------------

def _run_pibt_step(
    agv_ids: list[str],
    pos: dict[str, str],
    goal_map: dict[str, str],
    grid: GridMapSpec,
    priorities: list[str],
    rng: random.Random,
) -> dict[str, str]:
    """Single-step Priority Inheritance with Backtracking (PIBT) ensuring vertex + swap safety."""
    net = grid.network
    occupied_cur = {pos[a]: a for a in agv_ids}
    reserved_nxt: dict[str, str] = {}
    decided: dict[str, str] = {}

    def _pibt(aid: str, blocked_from: str | None) -> bool:
        cur_n = pos[aid]
        gl = goal_map.get(aid, cur_n)
        cands = [e.dst for e in net.out_edges(cur_n)]
        cands.append(cur_n)
        # Sort neighbors by L1 distance to goal + tiny deterministic tie-break
        cands.sort(key=lambda nb: (_grid_l1(nb, gl) + (0.05 if nb == cur_n else 0.0), rng.random()))
        for nxt in cands:
            if nxt in reserved_nxt:
                continue
            if blocked_from is not None and nxt == blocked_from:
                continue
            # Prevent opposing head-on swap if occupant of nxt already took cur_n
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


def _scale_a_worker(args: tuple[str, int, int, int]) -> dict[str, Any]:
    algo, n_agvs, horizon, sd = args
    sd = assert_carl_non_blind(sd)
    grid = build_scale_a_warehouse_80x60()
    init_pos, reqs = generate_lifelong_requests(grid, n_agvs, n_requests=n_agvs * 8, seed=sd)

    t_wall0 = time.perf_counter()
    t_cpu0 = time.process_time()
    agv_ids = sorted(init_pos.keys())
    pos: dict[str, str] = dict(init_pos)
    phase: dict[str, str] = {a: "idle" for a in agv_ids}
    cur_req: dict[str, tuple[str, str, str, int] | None] = {a: None for a in agv_ids}
    traces: dict[str, dict[int, str]] = {a: {0: pos[a]} for a in agv_ids}
    task_q: deque[tuple[str, str, str]] = deque(reqs)

    completed = 0
    wait_sum = 0
    stall_agent_steps = 0
    step_lats_ms: list[float] = []
    plan_calls = 0

    if algo == "PIBT_Light":
        rng = random.Random(sd + 19)
        age_start: dict[str, int] = {a: 0 for a in agv_ids}
        for t in range(horizon):
            ts0 = time.perf_counter()
            for aid in agv_ids:
                req = cur_req[aid]
                if req is not None:
                    rid, pu, do, rel_t = req
                    if phase[aid] == "to_pickup" and pos[aid] == pu:
                        phase[aid] = "to_dropoff"
                    elif phase[aid] == "to_dropoff" and pos[aid] == do:
                        completed += 1
                        wait_sum += max(0, t - rel_t)
                        phase[aid] = "idle"
                        cur_req[aid] = None
                if phase[aid] == "idle" and task_q:
                    rq_id, pu, do = task_q.popleft()
                    cur_req[aid] = (rq_id, pu, do, t)
                    age_start[aid] = t
                    phase[aid] = "to_dropoff" if pos[aid] == pu else "to_pickup"
            gmap = {
                a: (cur_req[a][1] if phase[a] == "to_pickup" else cur_req[a][2]) if cur_req[a] is not None else pos[a]
                for a in agv_ids
            }
            prio = sorted(agv_ids, key=lambda a: (0 if cur_req[a] is not None else 1, age_start[a], _grid_l1(pos[a], gmap[a]), a))
            nxt_pos = _run_pibt_step(agv_ids, pos, gmap, grid, prio, rng)
            for aid in agv_ids:
                if cur_req[aid] is not None and nxt_pos[aid] == pos[aid]:
                    stall_agent_steps += 1
                pos[aid] = nxt_pos[aid]
                traces[aid][t + 1] = pos[aid]
            plan_calls += len(agv_ids)
            step_lats_ms.append((time.perf_counter() - ts0) * 1000.0)
    else:
        use_sipp = (algo in ("Rust_SIPP_Slot", "Rust_SIPP_PartialCone"))
        is_ca = (algo == "Rust_CA_Star")
        is_cone_partial = (algo == "Rust_SIPP_PartialCone")
        # Bounded expansions + horizon covering 80x60 Manhattan spans avoids impossible-horizon timeouts
        m_exp = 1_500 if (not use_sipp and n_agvs >= 500) else 3_500
        planner = RustSpaceTimeAStarPlanner(max_speed=1.0, dt=1.0, max_expansions=m_exp, use_sipp=use_sipp)
        res_table = RustReservationTable.fast()
        plan_h = int(horizon) + 220
        rust_field: RustSlotField = planner.create_slot_field(
            grid.network, spatial_radius_L=0, temporal_radius_T=0, slot_delta=3,
            max_track_horizon=plan_h + 10, t_start=0, time_aware=True,
        )
        plan_steps: dict[str, dict[int, str]] = {a: {0: pos[a]} for a in agv_ids}
        plan_end_t: dict[str, int] = {a: 0 for a in agv_ids}
        for aid in agv_ids:
            res_table.reserve_node(pos[aid], Interval(0, plan_h), aid)

        for t in range(horizon):
            ts0 = time.perf_counter()
            if t > 0 and (t % 25 == 0):
                res_table.purge_before(t)
            if t > 0:
                for aid in agv_ids:
                    nxt = plan_steps[aid].get(t, pos[aid])
                    if cur_req[aid] is not None and nxt == pos[aid]:
                        stall_agent_steps += 1
                    pos[aid] = nxt
                    traces[aid][t] = nxt
                    req = cur_req[aid]
                    if req is not None:
                        _, pu, do, rel_t = req
                        if phase[aid] == "to_pickup" and nxt == pu and t >= plan_end_t[aid]:
                            phase[aid] = "need_dropoff"
                        elif phase[aid] == "to_dropoff" and nxt == do and t >= plan_end_t[aid]:
                            completed += 1
                            wait_sum += max(0, t - rel_t)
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
                r_lim = 0 if (is_ca or algo == "Rust_SIPP_Slot") else (1 if is_cone_partial else 2)
                leg_h = min(plan_h, t + 180)

                while pq_aids:
                    aid = pq_aids.popleft()
                    gl = goal_map[aid]
                    res_table.release_all(aid)
                    res_table.reserve_node(pos[aid], Interval(t, min(plan_h, t + 1)), aid)
                    p1, hits1 = planner.plan_leg(
                        grid.network, pos[aid], gl, t, res_table, rust_field, aid, leg_h,
                        goal_park_steps=2, alpha=1.0, beta=(0.0 if use_sipp else 0.5),
                        gamma=(0.0 if is_ca else 2.5), collect_blockers=(not is_ca),
                    )
                    plan_calls += 1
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

                    # Localized causal repair cone (1-hop single blocker swap preserving remaining fleet plans)
                    if retries[aid] < r_lim and uncommitted:
                        cands_b = {ow: int(cnt) for ow, cnt in hits1.items() if ow in uncommitted and ow != aid}
                        if cands_b:
                            bj = max(cands_b, key=lambda j: (cands_b[j], -len(uncommitted[j]), j))
                            saved_j = uncommitted.pop(bj)
                            res_table.release_all(bj)
                            res_table.reserve_node(pos[bj], Interval(t, min(plan_h, t + 1)), bj)
                            rust_field.remove_agv(bj)
                            retries[aid] += 1
                            p2, _ = planner.plan_leg(
                                grid.network, pos[aid], gl, t, res_table, rust_field, aid, leg_h,
                                goal_park_steps=2, alpha=1.0, beta=(0.0 if use_sipp else 0.5), gamma=2.5, collect_blockers=False,
                            )
                            plan_calls += 1
                            if p2 is not None:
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
            step_lats_ms.append((time.perf_counter() - ts0) * 1000.0)

    wall_s = time.perf_counter() - t_wall0
    cpu_s = time.process_time() - t_cpu0
    safe_ok, _ = verify_mapf_trace_safety(grid.network, traces)
    n_steps = max(1, len(step_lats_ms))
    miss_20 = round(100.0 * sum(1 for v in step_lats_ms if v > 20.0) / n_steps, 2)
    miss_50 = round(100.0 * sum(1 for v in step_lats_ms if v > 50.0) / n_steps, 2)
    return {
        "track": "Scale_A_Discrete",
        "algo": algo,
        "n_agvs": n_agvs,
        "horizon": horizon,
        "seed": sd,
        "completed_tasks": completed,
        "throughput": round(float(completed) / max(1, horizon), 4),
        "flow_per_100steps": round(100.0 * float(completed) / max(1, horizon), 2),
        "stall_rate_pct": round(100.0 * stall_agent_steps / max(1, n_agvs * horizon), 2),
        "zero_conflicts": bool(safe_ok),
        "step_p50_ms": _pct(step_lats_ms, 0.50),
        "step_p95_ms": _pct(step_lats_ms, 0.95),
        "step_p99_ms": _pct(step_lats_ms, 0.99),
        "deadline_miss_20ms_pct": miss_20,
        "deadline_miss_50ms_pct": miss_50,
        "wall_s": round(wall_s, 2),
        "cpu_s": round(cpu_s, 2),
        "peak_rss_mb": _get_peak_rss_mb(),
        "plan_calls": plan_calls,
    }


# ---------------------------------------------------------------------------
# Scale B: Full Continuous Physical Execution & Dynamic Recovery (8..100 AMRs)
# ---------------------------------------------------------------------------

def _scale_b_worker(args: tuple[str, int, int, str | None]) -> dict[str, Any]:
    pol, n_robots, sd, bundle_path = args
    sd = assert_carl_non_blind(sd)
    bundle = None
    if bundle_path is not None:
        with pathlib.Path(bundle_path).open("rb") as f:
            bundle = pickle.load(f)

    mp = build_scale_b_continuous_map(n_robots)
    hz = 160.0
    n_tasks = max(12, n_robots * 2)
    t_wall0 = time.perf_counter()
    t_cpu0 = time.process_time()

    sim = Task3RecoverySim(
        mp,
        pol,
        bundle=bundle,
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
    res = sim.run_episode(sim.build_controller(), controller_name=f"ScaleB_{pol}_{n_robots}")
    wall_s = time.perf_counter() - t_wall0
    cpu_s = time.process_time() - t_cpu0

    ev_lats = list(sim.decision_latencies_ms)
    miss_ev_20 = round(100.0 * sum(1 for v in ev_lats if v > 20.0) / max(1, len(ev_lats)), 2) if ev_lats else 0.0
    miss_ev_50 = round(100.0 * sum(1 for v in ev_lats if v > 50.0) / max(1, len(ev_lats)), 2) if ev_lats else 0.0
    min_cl = min(sim._min_clear_samples) if getattr(sim, "_min_clear_samples", None) else res.mean_min_clear_m
    return {
        "track": "Scale_B_Continuous",
        "policy": pol,
        "n_robots": n_robots,
        "total_tasks": n_tasks,
        "seed": sd,
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "completed_tasks": int(res.completed_tasks),
        "flow_per_min": round(60.0 * float(res.completed_tasks) / max(1.0, hz), 2),
        "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
        "min_clearance_m": round(float(min_cl), 4),
        "mean_min_clear_m": round(float(res.mean_min_clear_m), 4),
        "zero_collisions": bool(res.zero_collisions),
        "event_p95_ms": _pct(ev_lats, 0.95),
        "event_p99_ms": _pct(ev_lats, 0.99),
        "macro_tick_p95_ms": _pct(macro_tick_lats_ms, 0.95),
        "macro_tick_p99_ms": _pct(macro_tick_lats_ms, 0.99),
        "deadline_miss_20ms_pct": miss_ev_20,
        "deadline_miss_50ms_pct": miss_ev_50,
        "wall_s": round(wall_s, 2),
        "cpu_s": round(cpu_s, 2),
        "real_time_mult": round(hz / max(0.01, wall_s), 3),
        "peak_rss_mb": _get_peak_rss_mb(),
    }


def main() -> None:
    CARL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()

    # Track Scale A: Discrete 500-Step Parity up to 1000 AGVs (with immediate checkpoint write)
    print("=== [Task 5 Scale A] Discrete Lifelong Parity (100 -> 1000 AGVs, 500 steps) ===", flush=True)
    a_scales = (100, 200, 300, 500, 1000)
    a_algos = ("PIBT_Light", "Rust_CA_Star", "Rust_CPS_AStar", "Rust_SIPP_Slot", "Rust_SIPP_PartialCone")
    cache_a = CARL_OUT_DIR / "dual_track_scale_a_cache.json"
    if cache_a.exists():
        a_rows = json.loads(cache_a.read_text(encoding="utf-8"))
        print(f"  Loaded cached Scale A rows ({len(a_rows)}) -> {cache_a.name}", flush=True)
    else:
        a_jobs = [(al, ag, 500, sd) for ag in sorted(a_scales, reverse=True) for al in a_algos for sd in (6001, 6002)]
        a_rows = []
        with ProcessPoolExecutor(max_workers=10) as pool:
            for f in as_completed([pool.submit(_scale_a_worker, j) for j in a_jobs]):
                a_rows.append(f.result())
        cache_a.write_text(json.dumps(a_rows, indent=2), encoding="utf-8")

    # Track Scale B: Continuous Physics & Recovery (8 -> 16 -> 32 -> 64 -> 100 AMRs) with progressive safety/compute gate
    print("=== [Task 5 Scale B] Continuous Physics Execution (8 -> 100 AMRs, Full Capsules & Shield) ===", flush=True)
    t3_b = CARL_OUT_DIR / "models" / "task3_eval_numpy_bundle.pkl"
    r2_b = CARL_OUT_DIR / "models" / "carl_eval_numpy_bundle.pkl"
    bundle_p = str(t3_b) if t3_b.exists() else (str(r2_b) if r2_b.exists() else None)
    b_pols = ("P3_1_Default", "Causal_Proactive_P31_Det", "ActionWindow_DFL_Policy") if t3_b.exists() else (("P3_1_Default", "Causal_Proactive_P31_Det", "L4_DFL_Policy") if bundle_p else ("P3_1_Default", "Causal_Proactive_P31_Det"))
    learned_name = b_pols[-1]

    b_rows: list[dict[str, Any]] = []
    b_tiers = (8, 16, 32, 64, 100)
    stopped_tier_reason: str | None = None
    for nr in b_tiers:
        jobs_b = [(p, nr, sd, bundle_p if p == learned_name else None) for p in b_pols for sd in (6001, 6002)]
        tier_rows: list[dict[str, Any]] = []
        with ProcessPoolExecutor(max_workers=6) as pool:
            for f in as_completed([pool.submit(_scale_b_worker, j) for j in jobs_b]):
                tier_rows.append(f.result())
        b_rows.extend(tier_rows)
        all_safe = all(r["zero_collisions"] for r in tier_rows)
        max_wall = max(r["wall_s"] for r in tier_rows)
        print(f"  [Scale B N={nr:3d}] MaxWall={max_wall:6.1f}s ZeroCol={all_safe} BestComp={max(r['comp_rate'] for r in tier_rows):.2%}", flush=True)
        # Progressive compute/safety budget gate: halt upward scaling if a single episode crosses 180s or collides
        if not all_safe or max_wall > 180.0:
            stopped_tier_reason = f"Stopped at N={nr} (all_safe={all_safe}, max_wall_s={max_wall:.1f}s)"
            break

    payload = {
        "wall_s": round(time.perf_counter() - t_all, 2),
        "scale_a_rows": a_rows,
        "scale_b_rows": b_rows,
        "scale_b_gate_stop": stopped_tier_reason,
    }
    (CARL_OUT_DIR / "dual_track_scalability_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    # Render crisp dual-track Markdown table strictly separating Scale A & Scale B
    md = [
        "# Task 5: Dual-Track Scalability Report (`Scale A` Discrete vs `Scale B` Continuous Physics)",
        "",
        f"> 严格分轨：Scale A 测算 `500` 步离散持续规划（至 `1000` AGVs）；Scale B 测算全车体几何+扫掠安全+物理恢复（`8–100` AMRs，绝不以简化碰撞换规模） · 总耗时 `{payload['wall_s']:.1f} s`",
        "",
        "## 一、Scale A · 原论文尺度对等离散规划（`ScaleA_Warehouse_80x60`, 500 步）",
        "| AGVs | 算法 | 完单数 | 吞吐率 (req/step) | 单步 P95 / P99 (ms) | `>20ms` 违约% | `>50ms` 违约% | ZeroConf | CPU / PeakRSS |",
        "|---:|---|---:|---:|---|---:|---:|:---:|---|",
    ]
    for ag in a_scales:
        for al in a_algos:
            sub = [r for r in a_rows if r["n_agvs"] == ag and r["algo"] == al]
            if not sub:
                continue
            md.append(
                f"| {ag} | `{al}` | {sum(r['completed_tasks'] for r in sub)/len(sub):.0f} | "
                f"{sum(r['throughput'] for r in sub)/len(sub):.4f} | "
                f"{max(r['step_p95_ms'] for r in sub):.2f} / {max(r['step_p99_ms'] for r in sub):.2f} | "
                f"{sum(r['deadline_miss_20ms_pct'] for r in sub)/len(sub):.1f}% | "
                f"{sum(r['deadline_miss_50ms_pct'] for r in sub)/len(sub):.1f}% | "
                f"`{all(r['zero_conflicts'] for r in sub)}` | "
                f"{sum(r['cpu_s'] for r in sub)/len(sub):.1f}s / {max(r['peak_rss_mb'] for r in sub):.0f}MB |"
            )

    md.extend([
        "",
        "## 二、Scale B · 完整连续物理执行与恢复扩展（全胶囊车体 + 5 子步扫掠 + 防碰撞护盾）",
        f"> Tier Gate 状态: `{stopped_tier_reason or 'All planned continuous tiers completed safely'}`",
        "",
        "| AMRs | 策略 | 完工率 | 吞吐 (tasks/min) | 最小净空 (m) | 事件 P95/P99 (ms) | 宏观步 P95 (ms) | 实测实时倍率 | ZeroCol | PeakRSS |",
        "|---:|---|---:|---:|---:|---|---|---:|:---:|---:|",
    ])
    for nr in b_tiers:
        for p in b_pols:
            sub = [r for r in b_rows if r["n_robots"] == nr and r["policy"] == p]
            if not sub:
                continue
            md.append(
                f"| {nr} | `{p}` | **{100*sum(r['comp_rate'] for r in sub)/len(sub):.2f}%** | "
                f"{sum(r['flow_per_min'] for r in sub)/len(sub):.2f} | "
                f"{min(r['min_clearance_m'] for r in sub):.3f} | "
                f"{max(r['event_p95_ms'] for r in sub):.2f} / {max(r['event_p99_ms'] for r in sub):.2f} | "
                f"{max(r['macro_tick_p95_ms'] for r in sub):.2f} | "
                f"**{sum(r['real_time_mult'] for r in sub)/len(sub):.2f}x** | "
                f"`{all(r['zero_collisions'] for r in sub)}` | "
                f"{max(r['peak_rss_mb'] for r in sub):.0f}MB |"
            )
    (CARL_OUT_DIR / "dual_track_scalability_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 5 Dual-Track Scalability -> {CARL_OUT_DIR / 'dual_track_scalability_report.md'}", flush=True)


if __name__ == "__main__":
    main()
