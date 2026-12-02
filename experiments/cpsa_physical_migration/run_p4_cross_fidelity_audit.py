"""Task 5 & Task 6 (`P4`): Dual-Fidelity Cross-Validation, ETA Calibration & Rank Audit.

Runs strictly over DEV scenarios (`Map_A/B`, `Occluded_Jct`, `Workshop`, Cohort A
`topo4/track1` DEV seeds; blind `8001-8010` 100% untouched; ZERO RL training):
  1. Interface Contract & Telemetry Parity (`SubmitTransportTask`, `QueryETA`,
     `QueryOccupancy`, `QueryExecutionCommitment`, `ReceiveExecutionEvent`).
  2. Same-Task Baseline Comparison (`Discrete` vs old `U1a_R1` vs new `P3.1`)
     across 5 shared metric scenarios (`6001-6002`), including wall-clock compute cost.
  3. De-Confounded Fixed-Dispatch Replay (`enforce_dispatch_time=True`, ZERO fallback
     stealing) + Closed-Loop 5-Allocator Ranking Audit (`Spearman rho`, `Kendall tau`).
  4. Symmetric Cohort A Track B Policy Re-Audit (`topo4` `27101`, `track1` `2901`)
     comparing 7 frozen Track B policies across `Discrete` vs `P3.1` without stealing.
  5. Out-of-Sample Non-RL ETA Calibration (`fit=6001 -> test=6002`) measuring ETA MAE
     reduction and rank-alignment value on upper-level allocation decisions.

Usage:
    python -B -m experiments.cpsa_physical_migration.run_p4_cross_fidelity_audit
"""

from __future__ import annotations

import copy
import json
import math
import pathlib
import sys
import time
from typing import Any

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRATCH_DIR = ROOT / "_scratch"
EXPERIMENTS_DIR = ROOT / "experiments"
for _p in (ROOT, SCRATCH_DIR, EXPERIMENTS_DIR):
    if _p.exists() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from amr_sched.baselines.policy_registry import create_discrete_policy_env
from amr_sched.rl import compute_expert_v10_action_mask, compute_expert_v9_state
from experiments.cpsa_physical_migration.p3_1_recovery_executor import P3_1Config
from experiments.cpsa_physical_migration.p4_unified_interface import (
    DiscreteTransportBackend,
    P31PhysicalTransportBackend,
)
from experiments.foundation_audit.execution_interface import (
    ContinuousBackendAdapter,
    UnifiedBackendResult,
    UnifiedRobotSpec,
    UnifiedTaskSpec,
    network_to_metric_map,
    scale_network_for_calibration,
)
from experiments.foundation_audit.run_f1_f5_compatibility_audit import (
    ALLOCATOR_POLICIES,
    FORBIDDEN_BLIND_SEEDS,
    TRACK_B_POLICIES,
    _build_4topo_episode_spec,
    _build_workshop_episode_spec,
    _rank_corr,
    _sample_shared_scenario,
)
from experiments.res_guided_avoidance.metric_world import (
    MetricMap,
    build_grid_metric_map,
    build_occluded_junction_map,
    build_workshop_metric_map,
)

OUT_DIR = ROOT / "out" / "cpsa_physical_migration"
DEV_SEEDS = (6001, 6002)


def _mean(vals: list[float]) -> float:
    return sum(vals) / max(1, len(vals))


def _pearson(xs: list[float], ys: list[float]) -> float:
    if len(xs) < 3 or float(np.std(xs)) < 1e-9 or float(np.std(ys)) < 1e-9:
        return 0.0
    r = float(np.corrcoef(xs, ys)[0, 1])
    return 0.0 if not math.isfinite(r) else round(r, 4)


def _matched_leg_pearson(d_res: UnifiedBackendResult, c_res: UnifiedBackendResult) -> tuple[float, int]:
    d_l = {(lg.task_id, lg.phase): lg.actual_dur_s for lg in d_res.leg_records if lg.completed}
    c_l = {(lg.task_id, lg.phase): lg.actual_dur_s for lg in c_res.leg_records if lg.completed}
    keys = sorted(set(d_l) & set(c_l))
    if len(keys) < 3:
        return 0.0, len(keys)
    return _pearson([d_l[k] for k in keys], [c_l[k] for k in keys]), len(keys)


def _build_p4_shared_suite() -> list[dict[str, Any]]:
    """Construct matching DEV scenario specifications across 5 geometric regimes."""
    ma = build_grid_metric_map("Map_A", cell_m=2.6)
    mb = build_grid_metric_map("Map_B", cell_m=2.6)
    om = build_occluded_junction_map(cell_m=2.6)
    wm = build_workshop_metric_map()
    cfgs = [
        ("Map_A_8R_16T", ma, 8, 16, 260.0, False),
        ("Map_B_8R_16T", mb, 8, 16, 260.0, False),
        ("Occluded_Jct_6R_12T", om, 6, 12, 260.0, False),
        ("Workshop_MultiBay_6R_12T", wm, 6, 12, 450.0, True),
        ("Workshop_SpurContention_6R_10T", wm, 6, 10, 450.0, False),
    ]
    suite: list[dict[str, Any]] = []
    for sd in DEV_SEEDS:
        assert sd not in FORBIDDEN_BLIND_SEEDS
        for sid, mp, nr, nt, hz, dist_bay in cfgs:
            sp = _sample_shared_scenario(
                sid, mp, n_robots=nr, n_tasks=nt, seed=sd, horizon_s=hz, distinct_bays=dist_bay
            )
            sp["horizon_s"] = hz
            suite.append(sp)
    return suite


def audit_1_interface_contract(sp_grid: dict[str, Any], sp_ws: dict[str, Any]) -> dict[str, Any]:
    """Verify all 5 unified transport methods behave identically across Discrete & P3.1."""
    checks: list[dict[str, Any]] = []
    for sc_lbl, sp in (("Map_A", sp_grid), ("Workshop", sp_ws)):
        # Keep Workshop cohort completable within 450s so dynamic submission completion is directly verified
        init_tasks = list(sp["tasks"][:4]) if sc_lbl == "Workshop" else list(sp["tasks"][:-1])
        dyn_task = sp["tasks"][-1]
        dyn_spec = UnifiedTaskSpec(
            task_id=f"{dyn_task.task_id}_DYN",
            pickup=dyn_task.pickup,
            dropoff=dyn_task.dropoff,
            release_s=6.0,
            due_s=(dyn_task.due_s or 120.0) + 120.0,
            priority=dyn_task.priority,
            service_s=dyn_task.service_s,
        )
        d_be = DiscreteTransportBackend(
            f"contract_{sc_lbl}",
            sp["mmap"].network,
            list(init_tasks),
            list(sp["robots"]),
            policy="fifo+greedy",
            horizon_s=sp["horizon_s"],
            seed=sp["seed"],
        )
        c_be = P31PhysicalTransportBackend(
            f"contract_{sc_lbl}",
            sp["mmap"],
            list(init_tasks),
            list(sp["robots"]),
            policy="fifo+greedy",
            horizon_s=sp["horizon_s"],
            seed=sp["seed"],
        )
        row: dict[str, Any] = {"scenario": sc_lbl}
        for tag, be in (("discrete", d_be), ("p3_1", c_be)):
            be.step_until(8.0)
            sid = be.SubmitTransportTask(dyn_spec)
            eta = be.QueryETA(sid)
            occ = be.QueryOccupancy((8.0, 14.0))
            com = be.QueryExecutionCommitment(sp["robots"][0].robot_id)
            evs_mid = be.ReceiveExecutionEvent()
            res = be.run()
            evs_end = be.ReceiveExecutionEvent()
            ev_types = {e.event_type for e in evs_mid + evs_end}
            row[tag] = {
                "submitted_id": sid,
                "eta_status": eta.status,
                "eta_s": eta.planned_eta_s,
                "occ_busy": occ.busy_robots,
                "occ_nodes_n": len(occ.node_reservations),
                "com_phase": com.phase,
                "dyn_completed": sid in res.task_completions_s,
                "completed_tasks": res.completed_tasks,
                "total_tasks": res.total_tasks,
                "zero_collisions": res.zero_collisions,
                "has_submit_event": "TASK_SUBMITTED" in ev_types,
                "has_complete_event": "TASK_COMPLETED" in ev_types,
            }
        checks.append(row)
    contract_ok = all(
        c["discrete"]["dyn_completed"]
        and c["discrete"]["has_submit_event"]
        and c["discrete"]["has_complete_event"]
        and c["discrete"]["occ_nodes_n"] > 0
        and c["p3_1"]["dyn_completed"]
        and c["p3_1"]["zero_collisions"]
        and c["p3_1"]["has_submit_event"]
        and c["p3_1"]["has_complete_event"]
        and c["p3_1"]["occ_nodes_n"] > 0
        for c in checks
    )
    return {"contract_ok": bool(contract_ok), "rows": checks}


def audit_2_same_task_baseline(suite: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare Discrete vs Old U1a_R1 vs New P3.1 on shared DEV tasks (`fifo+greedy`)."""
    u1a_ad = ContinuousBackendAdapter()
    rows: list[dict[str, Any]] = []
    for sp in suite:
        t0 = time.perf_counter()
        d_res = DiscreteTransportBackend(
            sp["scenario_id"], sp["mmap"].network, list(sp["tasks"]), list(sp["robots"]),
            policy="fifo+greedy", horizon_s=sp["horizon_s"], seed=sp["seed"],
        ).run()
        d_ms = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        u_res = u1a_ad.run(
            sp["scenario_id"], sp["mmap"], list(sp["tasks"]), list(sp["robots"]),
            policy="fifo+greedy", horizon_s=sp["horizon_s"], seed=sp["seed"],
        )
        u_ms = (time.perf_counter() - t1) * 1000.0

        t2 = time.perf_counter()
        p_res = P31PhysicalTransportBackend(
            sp["scenario_id"], sp["mmap"], list(sp["tasks"]), list(sp["robots"]),
            policy="fifo+greedy", horizon_s=sp["horizon_s"], seed=sp["seed"],
        ).run()
        p_ms = (time.perf_counter() - t2) * 1000.0

        r_du, n_du = _matched_leg_pearson(d_res, u_res)
        r_dp, n_dp = _matched_leg_pearson(d_res, p_res)
        rows.append(
            {
                "scenario_id": sp["scenario_id"],
                "seed": sp["seed"],
                "total_tasks": len(sp["tasks"]),
                "disc_comp": d_res.completed_tasks,
                "u1a_comp": u_res.completed_tasks,
                "p31_comp": p_res.completed_tasks,
                "disc_mk_s": d_res.makespan_s,
                "u1a_mk_s": u_res.makespan_s,
                "p31_mk_s": p_res.makespan_s,
                "u1a_zcol": u_res.zero_collisions,
                "p31_zcol": p_res.zero_collisions,
                "u1a_wait": u_res.wait_ratio,
                "p31_wait": p_res.wait_ratio,
                "u1a_drift": int(u_res.meta.get("eta_drift_replans", 0)),
                "p31_drift": int(p_res.meta.get("eta_drift_replans", 0)),
                "p31_l2": int(p_res.meta.get("l2_local_repairs", 0)),
                "p31_l3": int(p_res.meta.get("l3_coop_sidesteps", 0)),
                "u1a_mae_eta": u_res.mae_eta_s,
                "p31_mae_eta": p_res.mae_eta_s,
                "leg_r_disc_u1a": r_du,
                "leg_r_disc_p31": r_dp,
                "disc_wall_ms": round(d_ms, 1),
                "u1a_wall_ms": round(u_ms, 1),
                "p31_wall_ms": round(p_ms, 1),
            }
        )
        print(
            f"[Audit2 | {sp['scenario_id']:28s} | s={sp['seed']}] "
            f"Comp D={d_res.completed_tasks} U1a={u_res.completed_tasks} P3.1={p_res.completed_tasks}/{len(sp['tasks'])} | "
            f"Safe P3.1={p_res.zero_collisions} Drift U1a={u_res.meta.get('eta_drift_replans',0)}->P3.1={p_res.meta.get('eta_drift_replans',0)}",
            flush=True,
        )
    return {"rows": rows}


def audit_3_fixed_and_closed_loop(suite: list[dict[str, Any]]) -> dict[str, Any]:
    """Run symmetric Fixed-Dispatch Replay (`enforce_dispatch_time=True`) & Closed-Loop rules."""
    u1a_ad = ContinuousBackendAdapter()
    rank_scenarios = [sp for sp in suite if sp["scenario_id"] != "Workshop_SpurContention_6R_10T"]
    fixed_rows: list[dict[str, Any]] = []
    closed_rows: list[dict[str, Any]] = []

    for sp in rank_scenarios:
        for pol in ALLOCATOR_POLICIES:
            d_be = DiscreteTransportBackend(
                sp["scenario_id"], sp["mmap"].network, list(sp["tasks"]), list(sp["robots"]),
                policy=pol, horizon_s=sp["horizon_s"], seed=sp["seed"],
            )
            d_res = d_be.run()
            # Capture true discrete dispatch step & assignment per task (NO stealing!)
            q_cnt: dict[str, int] = {}
            fixed_tasks: list[UnifiedTaskSpec] = []
            tk_by_id = {tk.task_id: tk for tk in d_be.sim.tasks}
            for ts in sorted(
                sp["tasks"],
                key=lambda x: (
                    tk_by_id[x.task_id].assigned_step if tk_by_id[x.task_id].assigned_step is not None else 10**9,
                    x.release_s,
                    x.task_id,
                ),
            ):
                tk = tk_by_id[ts.task_id]
                owner = str(tk.assigned_agv) if tk.assigned_agv is not None else None
                d_s = float(tk.assigned_step) * d_be.dt if tk.assigned_step is not None else None
                q_i = q_cnt.get(owner or "", 0)
                if owner is not None:
                    q_cnt[owner] = q_i + 1
                fixed_tasks.append(
                    UnifiedTaskSpec(
                        task_id=ts.task_id,
                        pickup=ts.pickup,
                        dropoff=ts.dropoff,
                        release_s=ts.release_s,
                        due_s=ts.due_s,
                        priority=ts.priority,
                        service_s=ts.service_s,
                        assigned_agv=owner,
                        dispatch_s=d_s,
                        queue_order=q_i,
                    )
                )

            # Symmetric Fixed Replay (enforce_dispatch_time=True on both Discrete and P3.1)
            fd_res = DiscreteTransportBackend(
                sp["scenario_id"], sp["mmap"].network, fixed_tasks, list(sp["robots"]),
                policy=f"fixed:{pol}", horizon_s=sp["horizon_s"], seed=sp["seed"],
                fixed_dispatches=True, enforce_dispatch_time=True,
            ).run()
            fp_res = P31PhysicalTransportBackend(
                sp["scenario_id"], sp["mmap"], fixed_tasks, list(sp["robots"]),
                policy=f"fixed:{pol}", horizon_s=sp["horizon_s"], seed=sp["seed"],
                fixed_dispatches=True, enforce_dispatch_time=True,
            ).run()
            fixed_rows.append(
                {
                    "scenario_id": sp["scenario_id"],
                    "seed": sp["seed"],
                    "policy": pol,
                    "total_tasks": len(fixed_tasks),
                    "disc_comp": fd_res.completed_tasks,
                    "p31_comp": fp_res.completed_tasks,
                    "disc_mk_s": fd_res.makespan_s,
                    "p31_mk_s": fp_res.makespan_s,
                    "disc_td_s": fd_res.total_tardiness_s,
                    "p31_td_s": fp_res.total_tardiness_s,
                    "p31_zcol": fp_res.zero_collisions,
                }
            )

            # Closed-Loop Rule Execution: Discrete vs Old U1a vs New P3.1
            u_cl = u1a_ad.run(
                sp["scenario_id"], sp["mmap"], list(sp["tasks"]), list(sp["robots"]),
                policy=pol, horizon_s=sp["horizon_s"], seed=sp["seed"],
            )
            p_cl = P31PhysicalTransportBackend(
                sp["scenario_id"], sp["mmap"], list(sp["tasks"]), list(sp["robots"]),
                policy=pol, horizon_s=sp["horizon_s"], seed=sp["seed"],
            ).run()
            closed_rows.append(
                {
                    "scenario_id": sp["scenario_id"],
                    "seed": sp["seed"],
                    "policy": pol,
                    "total_tasks": len(sp["tasks"]),
                    "disc_comp_rate": round(d_res.completed_tasks / max(1, len(sp["tasks"])), 4),
                    "u1a_comp_rate": round(u_cl.completed_tasks / max(1, len(sp["tasks"])), 4),
                    "p31_comp_rate": round(p_cl.completed_tasks / max(1, len(sp["tasks"])), 4),
                    "disc_mk_s": d_res.makespan_s,
                    "u1a_mk_s": u_cl.makespan_s,
                    "p31_mk_s": p_cl.makespan_s,
                    "disc_td_s": d_res.total_tardiness_s,
                    "u1a_td_s": u_cl.total_tardiness_s,
                    "p31_td_s": p_cl.total_tardiness_s,
                    "u1a_zcol": u_cl.zero_collisions,
                    "p31_zcol": p_cl.zero_collisions,
                }
            )
        print(f"[Audit3 | {sp['scenario_id']:28s} | s={sp['seed']}] completed 5 policies Fixed+ClosedLoop", flush=True)

    # Rank summary across policies
    def _agg_rank(rows_in: list[dict[str, Any]], d_key: str, c_key: str) -> tuple[float, float]:
        dv = [_mean([r[d_key] for r in rows_in if r["policy"] == p]) for p in ALLOCATOR_POLICIES]
        cv = [_mean([r[c_key] for r in rows_in if r["policy"] == p]) for p in ALLOCATOR_POLICIES]
        return _rank_corr(dv, cv)

    fixed_rho_td, fixed_tau_td = _agg_rank(fixed_rows, "disc_td_s", "p31_td_s")
    fixed_rho_mk, fixed_tau_mk = _agg_rank(fixed_rows, "disc_mk_s", "p31_mk_s")
    cl_u1a_rho_td, cl_u1a_tau_td = _agg_rank(closed_rows, "disc_td_s", "u1a_td_s")
    cl_p31_rho_td, cl_p31_tau_td = _agg_rank(closed_rows, "disc_td_s", "p31_td_s")
    cl_u1a_rho_mk, cl_u1a_tau_mk = _agg_rank(closed_rows, "disc_mk_s", "u1a_mk_s")
    cl_p31_rho_mk, cl_p31_tau_mk = _agg_rank(closed_rows, "disc_mk_s", "p31_mk_s")

    return {
        "fixed_rows": fixed_rows,
        "closed_rows": closed_rows,
        "summary": {
            "fixed_p31_td_rho": fixed_rho_td,
            "fixed_p31_td_tau": fixed_tau_td,
            "fixed_p31_mk_rho": fixed_rho_mk,
            "fixed_p31_mk_tau": fixed_tau_mk,
            "closed_u1a_td_rho": cl_u1a_rho_td,
            "closed_u1a_td_tau": cl_u1a_tau_td,
            "closed_p31_td_rho": cl_p31_rho_td,
            "closed_p31_td_tau": cl_p31_tau_td,
            "closed_u1a_mk_rho": cl_u1a_rho_mk,
            "closed_u1a_mk_tau": cl_u1a_tau_mk,
            "closed_p31_mk_rho": cl_p31_rho_mk,
            "closed_p31_mk_tau": cl_p31_tau_mk,
            "closed_p31_all_zero_col": all(r["p31_zcol"] for r in closed_rows),
            "fixed_p31_all_zero_col": all(r["p31_zcol"] for r in fixed_rows),
        },
    }


def _export_track_b_symmetric(policy_name: str, ep_spec: dict[str, Any]) -> dict[str, Any]:
    """Export frozen Track B policy assignments WITHOUT round-robin task stealing."""
    sc_copy = copy.deepcopy(ep_spec["scenario_tuple"])
    net, _, orig_agvs, _, _ = sc_copy
    seed = int(ep_spec["seed"])
    max_steps = int(ep_spec["max_steps"])
    assert seed not in FORBIDDEN_BLIND_SEEDS

    kind, ctrl, env = create_discrete_policy_env(
        policy_name,
        seed=seed,
        max_steps=max_steps,
        use_rust=True,
        p2_cfg=None,
        execution_aware=True,
        p4_choke_robust=True,
        allow_untrained=False,
    )
    obs, info = env.reset(seed=seed, options={"scenario_tuple": sc_copy})
    assert env.sim is not None and env.tracker is not None
    tm = False
    tr = False
    while not (tm or tr):
        if kind == "rule_v10":
            feats = compute_expert_v9_state(
                env.sim, env.tracker, last_replan_tick=env.last_replan_tick,
                recent_conflict_ticks=env.recent_conflict_ticks, decision_logs=env.decision_logs,
            )
            step_info = dict(info, action_mask=compute_expert_v10_action_mask(env.sim, env.last_replan_tick))
        elif kind == "v18":
            feats = ctrl.observe(env, obs)
            step_info = info
        else:
            feats = env.get_expert_v12_obs(obs)
            step_info = info
        act = ctrl.select_action(feats, step_info, sim=env.sim)
        pdg_mon = getattr(env, "_pdg_monitor", None)
        if pdg_mon is not None:
            act = int(pdg_mon.observe_and_maybe_escalate(env, step_info, act, proposer=getattr(env, "_raw_external_proposer", None)))
        obs, _, tm, tr, info = env.step(act)

    m = env.compute_episode_metrics()
    per_agv_counter: dict[str, int] = {}
    sorted_sim_tasks = sorted(
        env.sim.tasks,
        key=lambda t: (
            int(t.assigned_step) if t.assigned_step is not None else 10**9,
            int(t.release_step),
            str(t.task_id),
        ),
    )
    tasks_spec: list[UnifiedTaskSpec] = []
    for t in sorted_sim_tasks:
        agv_id = str(t.assigned_agv) if t.assigned_agv is not None else None
        q_ord = per_agv_counter.get(agv_id or "", 0)
        if agv_id is not None:
            per_agv_counter[agv_id] = q_ord + 1
        d_step = float(t.assigned_step) if t.assigned_step is not None else None
        tasks_spec.append(
            UnifiedTaskSpec(
                task_id=str(t.task_id),
                pickup=str(t.pickup),
                dropoff=str(t.dropoff),
                release_s=float(t.release_step),
                due_s=float(t.due_step) if t.due_step is not None else None,
                priority="urgent" if t.is_urgent else "normal",
                service_s=2.0,
                assigned_agv=agv_id,
                dispatch_s=d_step,
                queue_order=q_ord,
            )
        )
    robots_spec = [
        UnifiedRobotSpec(
            robot_id=str(a.agv_id), start_node=str(a.start_node),
            max_speed=float(a.max_speed), load_s=float(a.load_time), unload_s=0.0,
        )
        for a in orig_agvs
    ]
    return {
        "policy": policy_name,
        "episode_key": ep_spec["episode_key"],
        "suite": ep_spec["suite"],
        "seed": seed,
        "network": net,
        "tasks": tasks_spec,
        "robots": robots_spec,
        "orig_track_b_cmax": float(m["cmax"]),
        "orig_track_b_task_comp": float(m["task_completion_rate"]),
    }


def audit_4_cohort_a_track_b() -> dict[str, Any]:
    """Replay 7 frozen Track B policies symmetrically (`enforce_dispatch_time=True`) on Cohort A DEV."""
    episodes = [
        _build_4topo_episode_spec("narrow_spine", 27101, "standard"),
        _build_4topo_episode_spec("narrow_spine", 27102, "standard"),
        _build_workshop_episode_spec("track1", 2901, "normal"),
        _build_workshop_episode_spec("track1", 2902, "normal"),
    ]
    rows: list[dict[str, Any]] = []
    for ep in episodes:
        horizon = 420.0 if ep["suite"] == "topo4" else 480.0
        for pol in TRACK_B_POLICIES:
            exp = _export_track_b_symmetric(pol, ep)
            lbl = "Topo4_narrow_spine" if ep["suite"] == "topo4" else "Track1_Workshop"
            mmap = network_to_metric_map(lbl, exp["network"], half_width_m=1.45, macro_step_s=2.0)
            d_res = DiscreteTransportBackend(
                exp["episode_key"], exp["network"], exp["tasks"], exp["robots"],
                policy=f"trackb:{pol}", horizon_s=horizon, seed=exp["seed"],
                fixed_dispatches=True, enforce_dispatch_time=True,
            ).run()
            p_res = P31PhysicalTransportBackend(
                exp["episode_key"], mmap, exp["tasks"], exp["robots"],
                policy=f"trackb:{pol}", horizon_s=horizon, seed=exp["seed"],
                fixed_dispatches=True, enforce_dispatch_time=True,
            ).run()
            rows.append(
                {
                    "suite": ep["suite"],
                    "seed": ep["seed"],
                    "policy": pol,
                    "total_tasks": len(exp["tasks"]),
                    "orig_comp_rate": round(exp["orig_track_b_task_comp"], 4),
                    "disc_comp": d_res.completed_tasks,
                    "p31_comp": p_res.completed_tasks,
                    "disc_mk_s": d_res.makespan_s,
                    "p31_mk_s": p_res.makespan_s,
                    "disc_td_s": d_res.total_tardiness_s,
                    "p31_td_s": p_res.total_tardiness_s,
                    "p31_zcol": p_res.zero_collisions,
                    "p31_l2": int(p_res.meta.get("l2_local_repairs", 0)),
                    "p31_l3": int(p_res.meta.get("l3_coop_sidesteps", 0)),
                }
            )
            print(
                f"[Audit4 TrackB | {ep['suite']:6s} | s={ep['seed']} | {pol:18s}] Comp D={d_res.completed_tasks} P3.1={p_res.completed_tasks}/{len(exp['tasks'])} "
                f"mk D={d_res.makespan_s:.1f} P3.1={p_res.makespan_s:.1f} td D={d_res.total_tardiness_s:.1f} P3.1={p_res.total_tardiness_s:.1f} zcol={p_res.zero_collisions}",
                flush=True,
            )

    suite_corr: dict[str, Any] = {}
    for sl in ("topo4", "track1"):
        sub = [r for r in rows if r["suite"] == sl]
        d_mk_p = [_mean([r["disc_mk_s"] for r in sub if r["policy"] == p]) for p in TRACK_B_POLICIES]
        c_mk_p = [_mean([r["p31_mk_s"] for r in sub if r["policy"] == p]) for p in TRACK_B_POLICIES]
        d_td_p = [_mean([r["disc_td_s"] for r in sub if r["policy"] == p]) for p in TRACK_B_POLICIES]
        c_td_p = [_mean([r["p31_td_s"] for r in sub if r["policy"] == p]) for p in TRACK_B_POLICIES]
        d_cp_p = [_mean([r["disc_comp"] for r in sub if r["policy"] == p]) for p in TRACK_B_POLICIES]
        c_cp_p = [_mean([r["p31_comp"] for r in sub if r["policy"] == p]) for p in TRACK_B_POLICIES]
        r_mk, t_mk = _rank_corr(d_mk_p, c_mk_p)
        r_td, t_td = _rank_corr(d_td_p, c_td_p)
        r_cp, t_cp = _rank_corr(d_cp_p, c_cp_p)
        suite_corr[sl] = {
            "makespan_rho": r_mk,
            "makespan_tau": t_mk,
            "tardiness_rho": r_td,
            "tardiness_tau": t_td,
            "completion_rho": r_cp,
            "completion_tau": t_cp,
            "all_zero_col": all(r["p31_zcol"] for r in sub),
            "by_policy": {
                p: {
                    "disc_comp": round(d_cp_p[i], 2),
                    "p31_comp": round(c_cp_p[i], 2),
                    "disc_mk": round(d_mk_p[i], 2),
                    "p31_mk": round(c_mk_p[i], 2),
                    "disc_td": round(d_td_p[i], 2),
                    "p31_td": round(c_td_p[i], 2),
                }
                for i, p in enumerate(TRACK_B_POLICIES)
            },
        }
    return {"rows": rows, "correlations": suite_corr}


def audit_5_eta_calibration(suite: list[dict[str, Any]]) -> dict[str, Any]:
    """Out-of-sample non-RL ETA calibration (`fit=6001 -> test=6002`) vs P3.1 physical truth."""
    train = [sp for sp in suite if sp["seed"] == 6001 and sp["scenario_id"] != "Workshop_SpurContention_6R_10T"]
    test = [sp for sp in suite if sp["seed"] == 6002 and sp["scenario_id"] != "Workshop_SpurContention_6R_10T"]

    scale_by_sc: dict[str, float] = {}
    X_tr, y_tr = [], []
    for sp in train:
        d_res = DiscreteTransportBackend(
            sp["scenario_id"], sp["mmap"].network, list(sp["tasks"]), list(sp["robots"]),
            policy="fifo+greedy", horizon_s=sp["horizon_s"], seed=sp["seed"],
        ).run()
        p_res = P31PhysicalTransportBackend(
            sp["scenario_id"], sp["mmap"], list(sp["tasks"]), list(sp["robots"]),
            policy="fifo+greedy", horizon_s=sp["horizon_s"], seed=sp["seed"],
        ).run()
        dl_m = {(lg.task_id, lg.phase): lg for lg in d_res.leg_records if lg.completed}
        pl_m = {(lg.task_id, lg.phase): lg for lg in p_res.leg_records if lg.completed}
        ratios = []
        dens = len(sp["robots"]) / max(1.0, float(len(sp["mmap"].network.nodes)))
        for k in sorted(set(dl_m) & set(pl_m)):
            dl, pl = dl_m[k], pl_m[k]
            if dl.actual_dur_s >= 2.0:
                ratios.append(dl.actual_dur_s / max(0.5, pl.actual_dur_s))
            det = max(1.0, pl.graph_shortest_m / max(0.5, pl.euclidean_m))
            X_tr.append([1.0, float(dl.planned_dur_s), float(pl.graph_shortest_m), float(det), float(dens)])
            y_tr.append(float(pl.actual_dur_s))
        scale_by_sc[sp["scenario_id"]] = round(float(np.median(ratios)) if ratios else 0.85, 4)

    X_np = np.asarray(X_tr, dtype=float)
    y_np = np.asarray(y_tr, dtype=float)
    reg = np.eye(X_np.shape[1]) * 1e-2
    reg[0, 0] = 0.0
    w_lin = np.linalg.solve(X_np.T @ X_np + reg, X_np.T @ y_np)

    raw_leg_err, cal_leg_err, lin_leg_err = [], [], []
    raw_mk_err, cal_mk_err = [], []
    raw_rank_d, cal_rank_d, p31_rank_gt = {p: [] for p in ALLOCATOR_POLICIES}, {p: [] for p in ALLOCATOR_POLICIES}, {p: [] for p in ALLOCATOR_POLICIES}

    for sp in test:
        sc_id = sp["scenario_id"]
        s_scale = scale_by_sc.get(sc_id, 0.85)
        cal_net = scale_network_for_calibration(sp["mmap"].network, global_speed_scale=s_scale)
        cal_robots = [
            UnifiedRobotSpec(r.robot_id, r.start_node, max_speed=round(r.max_speed * s_scale, 4), load_s=r.load_s, unload_s=r.unload_s)
            for r in sp["robots"]
        ]
        dens = len(sp["robots"]) / max(1.0, float(len(sp["mmap"].network.nodes)))
        for pol in ALLOCATOR_POLICIES:
            d_raw = DiscreteTransportBackend(sc_id, sp["mmap"].network, list(sp["tasks"]), list(sp["robots"]), policy=pol, horizon_s=sp["horizon_s"], seed=sp["seed"]).run()
            d_cal = DiscreteTransportBackend(f"{sc_id}_cal", cal_net, list(sp["tasks"]), cal_robots, policy=pol, horizon_s=sp["horizon_s"], seed=sp["seed"]).run()
            p_gt = P31PhysicalTransportBackend(sc_id, sp["mmap"], list(sp["tasks"]), list(sp["robots"]), policy=pol, horizon_s=sp["horizon_s"], seed=sp["seed"]).run()
            raw_mk_err.append(abs(d_raw.makespan_s - p_gt.makespan_s))
            cal_mk_err.append(abs(d_cal.makespan_s - p_gt.makespan_s))
            raw_rank_d[pol].append(d_raw.total_tardiness_s)
            cal_rank_d[pol].append(d_cal.total_tardiness_s)
            p31_rank_gt[pol].append(p_gt.total_tardiness_s)
            if pol == "fifo+greedy":
                pl_m = {(lg.task_id, lg.phase): lg for lg in p_gt.leg_records if lg.completed}
                dr_m = {(lg.task_id, lg.phase): lg for lg in d_raw.leg_records if lg.completed}
                dc_m = {(lg.task_id, lg.phase): lg for lg in d_cal.leg_records if lg.completed}
                for k in sorted(set(pl_m) & set(dr_m) & set(dc_m)):
                    pl, dr, dc = pl_m[k], dr_m[k], dc_m[k]
                    det = max(1.0, pl.graph_shortest_m / max(0.5, pl.euclidean_m))
                    y_hat = float(np.asarray([1.0, dr.planned_dur_s, pl.graph_shortest_m, det, dens]) @ w_lin)
                    raw_leg_err.append(abs(pl.actual_dur_s - dr.actual_dur_s))
                    cal_leg_err.append(abs(pl.actual_dur_s - dc.actual_dur_s))
                    lin_leg_err.append(abs(pl.actual_dur_s - y_hat))

    rho_r, tau_r = _rank_corr([_mean(raw_rank_d[p]) for p in ALLOCATOR_POLICIES], [_mean(p31_rank_gt[p]) for p in ALLOCATOR_POLICIES])
    rho_c, tau_c = _rank_corr([_mean(cal_rank_d[p]) for p in ALLOCATOR_POLICIES], [_mean(p31_rank_gt[p]) for p in ALLOCATOR_POLICIES])
    return {
        "fitted_scales": scale_by_sc,
        "raw_leg_mae_s": round(float(np.mean(raw_leg_err)) if raw_leg_err else 0.0, 2),
        "cal_sim_leg_mae_s": round(float(np.mean(cal_leg_err)) if cal_leg_err else 0.0, 2),
        "cal_ridge_leg_mae_s": round(float(np.mean(lin_leg_err)) if lin_leg_err else 0.0, 2),
        "raw_mk_mae_s": round(float(np.mean(raw_mk_err)) if raw_mk_err else 0.0, 2),
        "cal_mk_mae_s": round(float(np.mean(cal_mk_err)) if cal_mk_err else 0.0, 2),
        "tardiness_rank_raw": {"rho": rho_r, "tau": tau_r},
        "tardiness_rank_cal": {"rho": rho_c, "tau": tau_c},
    }


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--refresh-a1-a4", action="store_true", help="Re-run Audit 1 & Audit 4 cleanly and merge with existing JSON.")
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()
    suite = _build_p4_shared_suite()
    sp_ma = next(sp for sp in suite if sp["scenario_id"] == "Map_A_8R_16T" and sp["seed"] == 6001)
    sp_ws = next(sp for sp in suite if sp["scenario_id"] == "Workshop_MultiBay_6R_12T" and sp["seed"] == 6001)

    report_json = OUT_DIR / "p4_cross_fidelity_report.json"
    if args.refresh_a1_a4 and report_json.exists():
        prev = json.loads(report_json.read_text(encoding="utf-8"))
        a1 = audit_1_interface_contract(sp_ma, sp_ws)
        print(f"=== [Audit 1] Unified Interface Contract Parity: ok={a1['contract_ok']} ===", flush=True)
        a2 = prev["audit2_same_task"]
        a3 = prev["audit3_fixed_and_closed"]
        a4 = audit_4_cohort_a_track_b()
        print(f"=== [Audit 4] Cohort A Correlations: {a4['correlations']} ===", flush=True)
        a5 = prev["audit5_eta_calibration"]
        wall_total = round(prev["wall_s"] + (time.perf_counter() - t_all), 2)
    else:
        a1 = audit_1_interface_contract(sp_ma, sp_ws)
        print(f"=== [Audit 1] Unified Interface Contract Parity: ok={a1['contract_ok']} ===", flush=True)
        a2 = audit_2_same_task_baseline(suite)
        a3 = audit_3_fixed_and_closed_loop(suite)
        print(f"=== [Audit 3] Ranking Summary: {a3['summary']} ===", flush=True)
        a4 = audit_4_cohort_a_track_b()
        print(f"=== [Audit 4] Cohort A Correlations: {a4['correlations']} ===", flush=True)
        a5 = audit_5_eta_calibration(suite)
        print(f"=== [Audit 5] Out-of-Sample ETA Calibration: {a5} ===", flush=True)
        wall_total = round(time.perf_counter() - t_all, 2)

    payload = {
        "wall_s": wall_total,
        "audit1_contract": a1,
        "audit2_same_task": a2,
        "audit3_fixed_and_closed": a3,
        "audit4_cohort_a": a4,
        "audit5_eta_calibration": a5,
    }
    report_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 5–6 (`P4`): 双保真度统一接口与跨保真度兼容性验证报告",
        "",
        f"> 总耗时: `{payload['wall_s']:.2f} s` · DEV 种子 `[6001, 6002]` + Cohort A DEV (`topo4 27101-27102`, `track1 2901-2902`)；盲测 `8001-8010` 零触碰，无任何新 RL 训练。",
        "",
        "## 一、Audit 1: 五项统一接口契约与事件语义一致性",
        f"- 统一契约校验 (`SubmitTransportTask` / `QueryETA` / `QueryOccupancy` / `QueryExecutionCommitment` / `ReceiveExecutionEvent`): **`{a1['contract_ok']}`**",
        "",
        "## 二、Audit 2: 同任务/同几何基线对比 (`Discrete` vs 旧 `U1a_R1` vs 新 `P3.1`)",
        "| 场景 | Seed | Comp (D / U1a / P3.1) | Makespan (D / U1a / P3.1) | Safe (U1a / P3.1) | Drift (U1a / P3.1) | `P3.1` L2/L3 | Leg `r` (U1a / P3.1) | Wall ms (D / P3.1) |",
        "|---|---:|---|---|---:|---:|---:|---:|---|",
    ]
    for r in a2["rows"]:
        md.append(
            f"| `{r['scenario_id']}` | {r['seed']} | {r['disc_comp']}/{r['u1a_comp']}/{r['p31_comp']} ({r['total_tasks']}) | "
            f"{r['disc_mk_s']:.1f}/{r['u1a_mk_s']:.1f}/{r['p31_mk_s']:.1f} | {r['u1a_zcol']}/{r['p31_zcol']} | "
            f"{r['u1a_drift']}/{r['p31_drift']} | {r['p31_l2']}/{r['p31_l3']} | "
            f"{r['leg_r_disc_u1a']:.3f}/{r['leg_r_disc_p31']:.3f} | {r['disc_wall_ms']:.1f}/{r['p31_wall_ms']:.1f} |"
        )
    s3 = a3["summary"]
    md.extend([
        "",
        "## 三、Audit 3: 去混淆定排派发复现与五类固定分配规则排序一致性",
        f"- 对称定排复现 (`enforce_dispatch_time=True`, 零偷任务): `ZeroCol={s3['fixed_p31_all_zero_col']}`, Tardiness `rho={s3['fixed_p31_td_rho']}`, `tau={s3['fixed_p31_td_tau']}`, Makespan `rho={s3['fixed_p31_mk_rho']}`, `tau={s3['fixed_p31_mk_tau']}`",
        f"- 闭环规则排序一致性 (`U1a` -> `P3.1`): Tardiness `rho: {s3['closed_u1a_td_rho']} -> {s3['closed_p31_td_rho']}` (`tau: {s3['closed_u1a_td_tau']} -> {s3['closed_p31_td_tau']}`), Makespan `rho: {s3['closed_u1a_mk_rho']} -> {s3['closed_p31_mk_rho']}`, `ZeroCol={s3['closed_p31_all_zero_col']}`",
        "",
        "## 四、Audit 4: Track B 冻结策略对称复核 (`enforce_dispatch_time=True`, 零轮询补分配)",
    ])
    for sl, cv in a4["correlations"].items():
        md.append(
            f"- `{sl}`: Tardiness `rho={cv['tardiness_rho']}, tau={cv['tardiness_tau']}` | Makespan `rho={cv['makespan_rho']}, tau={cv['makespan_tau']}` | Completion `rho={cv['completion_rho']}` | `ZeroCol={cv['all_zero_col']}`"
        )
    md.extend([
        "",
        "## 五、Audit 5: 非 RL 跨保真 ETA 校准价值 (`fit=6001 -> eval=6002`)",
        f"- 拟合速度比: `{a5['fitted_scales']}`",
        f"- Held-out Leg MAE: Raw Discrete `{a5['raw_leg_mae_s']:.2f} s` -> Speed-Scale `{a5['cal_sim_leg_mae_s']:.2f} s` / Ridge `{a5['cal_ridge_leg_mae_s']:.2f} s`",
        f"- Held-out Makespan MAE: `{a5['raw_mk_mae_s']:.2f} s` -> `{a5['cal_mk_mae_s']:.2f} s`",
        f"- Tardiness 策略排序 (`Raw` -> `Cal`): `rho={a5['tardiness_rank_raw']['rho']} -> {a5['tardiness_rank_cal']['rho']}` (`tau={a5['tardiness_rank_raw']['tau']} -> {a5['tardiness_rank_cal']['tau']}`)",
    ])
    (OUT_DIR / "p4_cross_fidelity_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved P4 report -> {OUT_DIR / 'p4_cross_fidelity_report.md'}", flush=True)


if __name__ == "__main__":
    main()
