"""Phase I (`IF-EA-CPSIPP-FINAL-CONFIRMATION-AND-RAWSIMO-01`): Pre-Unseal Audit & Single-Shot Blind Holdout (`8001..8010`).

Strictly enforces Research Brain rules:
  - Stage I.1 (`audit_pre_unseal_consistency`): audits Task 0 18-file manifest, final closure source SHA-256s,
    frozen RL weights SHA-256 (`Train [6001..6004]`), zero prior `8001..8010` contamination in `out/`,
    Python/Rust 240-step differential parity, adversarial shield regression, and writes `pre_registered_protocol.json`
    BEFORE any blind seed (`8001..8010`) is unsealed.
  - Stage I.2-I.3 (`run_single_shot_blind_suite`): evaluates ALL 13 frozen arms across `8001..8010` once
    (Discrete MapB/ScaleA + 1,560 Continuous Physical runs + N=100 160s RT runs + Gazebo L3b RL motor gate check),
    keeping `assert_non_blind_seed` intact everywhere else. NEVER used to re-tune frozen models/parameters.
"""

from __future__ import annotations

import argparse
from collections import deque
from concurrent.futures import ProcessPoolExecutor, as_completed
import hashlib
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

from amr_sched.planners.base import PlannedPath
from amr_sched.reservation import Interval
from amr_sched.rust_reservation import RustReservationTable
from experiments.care_rl_scale.continuous_scale_eval import build_scale_b_warehouse_120x80
from experiments.care_unified_cpsa.cone_planner_ablation import _pct_loc
from experiments.care_unified_cpsa.unseen_statistical_confirmation import build_step6_scenario
from experiments.carl_decision_value.causal_integrity import _paired_stats
from experiments.carl_decision_value.uncertainty_suite import HET_CLASSES, UncertaintySpec
from experiments.carl_decision_value.unseen_topologies import build_scale_a_warehouse_80x60, build_scale_b_continuous_map
from experiments.cpsa_adaptive_traffic import ADAPTIVE_OUT_DIR, FORBIDDEN_BLIND_SEEDS, assert_adaptive_non_blind, get_peak_rss_mb, stable_str_seed
from experiments.cpsa_adaptive_traffic.reproducibility_and_safety import ExogenousTrajectory
from experiments.cpsa_adaptive_traffic.rust_engine import RustAdaptiveContext
from experiments.cpsa_scientific_attribution.external_benchmark_pilot import lift_movingai_to_metric_map
from experiments.cpsa_scientific_attribution.foundation_manifest import build_frozen_manifest, verify_manifest_unchanged
from experiments.ea_cpsipp_closure import CLOSURE_OUT_DIR
from experiments.ea_cpsipp_closure.ea_cpsipp_attribution import CLOSURE_MECHS
from experiments.ea_cpsipp_closure.evidence_refresh import run_adversarial_shield_regression, run_stepwise_differential_audit
from experiments.ea_cpsipp_closure.genuine_rl_discovery import GenuineClosureRLSim, _np_mlp_forward
from experiments.ea_cpsipp_closure.realtime_ea_scale import RealtimeEACPSIPPSim
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO, wrap_pi
from experiments.track_r_cpsa.cpsa_pure_runner import enforce_step_mutex_and_sync, expand_planned_to_step_positions, verify_mapf_trace_safety
from experiments.track_r_cpsa.maps_and_workloads import GridMapSpec, build_official_trc_map, generate_lifelong_requests
from experiments.track_r_cpsa.rust_sipp_accel import _rust_hold_or_evade

BLIND_OUT_DIR: pathlib.Path = ROOT / "out" / "final_blind_confirmation"
BLIND_SEEDS_ALL: tuple[int, ...] = tuple(range(8001, 8011))
RT_BLIND_SEEDS: tuple[int, ...] = (8001, 8002, 8003)

UNSEAL_AUTH_TOKEN = "IF-EA-CPSIPP-FINAL-CONFIRMATION-AND-RAWSIMO-01"

CONTINUOUS_ARMS: tuple[str, ...] = (
    "C0_CAStar",
    "C1_CPSAStar_L1T1",
    "S0_Orig_SIPP",
    "H0_StaticLTM_SIPP",
    "H2_TV_SIPP_Single",
    "H3_TV_SIPP_Pareto",
    "H4_EA_CPSIPP_Full",
    "H4b_FilteredExec",
    "H4b_NoCone",
    "Det_Adaptive_Mode_Rule",
    "IDEA_A_SeqPPO_ModeBudget",
    "IDEA_D_SMDP_DDQN_Fresh",
    "IDEA_E_SafeSpeedGate_PPO",
)
DET_ARMS: tuple[str, ...] = (
    "S0_Orig_SIPP",
    "H0_StaticLTM_SIPP",
    "H2_TV_SIPP_Single",
    "H3_TV_SIPP_Pareto",
    "H4_EA_CPSIPP_Full",
    "H4b_FilteredExec",
    "H4b_NoCone",
    "Det_Adaptive_Mode_Rule",
)
RL_ARMS: tuple[str, ...] = (
    "IDEA_A_SeqPPO_ModeBudget",
    "IDEA_D_SMDP_DDQN_Fresh",
    "IDEA_E_SafeSpeedGate_PPO",
)
DISCRETE_ARMS: tuple[str, ...] = (
    "C0_CAStar",
    "C1_CPSAStar_L1T1",
    "S0_Orig_SIPP",
    "H0_StaticLTM_SIPP",
    "H2_TV_SIPP_Single",
    "H3_TV_SIPP_Pareto",
)
CONT_SCENARIOS: tuple[str, ...] = (
    "Unseen_CrossDock_28x28",
    "Unseen_MergeLoop_24x24",
    "Unseen_BotNeckHub_32x28",
    "Unseen_AisleGrid_36x32",
)


def _sha256_file(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for ch in iter(lambda: f.read(65536), b""):
            h.update(ch)
    return h.hexdigest()


def _build_blind_exogenous_trajectory(
    scenario: str,
    spec: UncertaintySpec,
    seed: int,
    n_robots: int,
    n_tasks: int,
    horizon_s: float,
    disturb_slow_prob: float,
    auth_token: str,
) -> ExogenousTrajectory:
    """Exact mirror of `build_exogenous_trajectory` strictly unlocked only for one-shot blind seeds 8001..8010."""
    if auth_token != UNSEAL_AUTH_TOKEN:
        raise PermissionError("Unauthorized blind seed access.")
    sd = int(seed)
    if sd not in FORBIDDEN_BLIND_SEEDS:
        raise ValueError(f"Expected blind seed in 8001..8010, got {sd}")
    salt = stable_str_seed(f"{scenario}:{spec.name}")
    rng_srv = random.Random((sd * 7919 + salt) & 0x7FFFFFFF)
    rng_slow = random.Random((sd * 104729 + salt * 31 + 17) & 0x7FFFFFFF)

    srv_list: list[float] = []
    mean_s = max(0.5, float(spec.service_mean_s))
    cv = max(0.0, float(spec.service_cv))
    for _ in range(max(1, n_tasks + 16)):
        if cv <= 1e-6:
            v = round(round(mean_s / DT_MICRO) * DT_MICRO, 2)
        else:
            s2 = math.log(1.0 + cv * cv)
            mu = math.log(mean_s) - 0.5 * s2
            raw = max(DT_MICRO, min(mean_s * 4.5, rng_srv.lognormvariate(mu, math.sqrt(s2))))
            v = round(round(raw / DT_MICRO) * DT_MICRO, 2)
        srv_list.append(v)

    het_mults = [HET_CLASSES[i % len(HET_CLASSES)][1] if spec.heterogeneous else 1.0 for i in range(n_robots)]
    n_ticks = int(math.ceil(horizon_s / 2.0)) + 4
    slow_grid: list[list[float]] = []
    for _tk in range(n_ticks):
        row = []
        for _ri in range(n_robots):
            if rng_slow.random() < disturb_slow_prob:
                row.append(round(rng_slow.uniform(0.65, 0.90), 6))
            else:
                row.append(1.0)
        slow_grid.append(row)

    return ExogenousTrajectory(
        scenario=scenario,
        regime_name=spec.name,
        seed=sd,
        unc_salt=salt,
        service_by_task_idx=srv_list,
        het_speed_mult_by_idx=het_mults,
        slow_by_tick_robot=slow_grid,
    )


class UnifiedBlindEvalSim(GenuineClosureRLSim):
    """Unifies all 13 frozen arms under identical continuous physics & logs latency, wait, flow, and due misses."""

    def __init__(self, mp: Any, arm: str, spec: UncertaintySpec, exo: Any, **kw: Any) -> None:
        self._blind_arm = arm
        self.per_call_lat_ms: list[float] = []
        self.anytime_cuts: int = 0
        self._flow_times_s: list[float] = []
        rl_arg = arm if arm in ("Det_Adaptive_Mode_Rule", "IDEA_A_SeqPPO_ModeBudget", "IDEA_D_SMDP_DDQN_Fresh", "IDEA_E_SafeSpeedGate_PPO") else "H4b_Det_FilteredExec"
        super().__init__(mp, rl_arg, spec, exo, **kw)
        if arm in CLOSURE_MECHS:
            self.mech_name = arm
            self.mspec = dict(CLOSURE_MECHS[arm])

    def _plan_robot(self, rid: str, goal_node: str, t_tick: int) -> bool:
        t0 = time.perf_counter_ns()
        ok = super()._plan_robot(rid, goal_node, t_tick)
        self.per_call_lat_ms.append((time.perf_counter_ns() - t0) / 1e6)
        if self._atc_ctx is not None and self._atc_ctx.last_anytime_cut:
            self.anytime_cuts += 1
        return ok

    def _step_micro(self, *args: Any, **kwargs: Any) -> None:
        active_before = {rid: self.robots[rid].cur_task for rid in self.robot_ids if self.robots[rid].cur_task is not None and self.robots[rid].phase == "to_dropoff"}
        prev_done = int(self.completed_tasks)
        super()._step_micro(*args, **kwargs)
        if self.completed_tasks > prev_done:
            for rid, tk in active_before.items():
                if self.robots[rid].phase == "idle":
                    rel = float(getattr(tk, "release_s", 0.0))
                    self._flow_times_s.append(max(0.0, float(self.t_s) - rel))


def audit_pre_unseal_consistency() -> dict[str, Any]:
    """Phase I.1: Strict consistency, non-contamination, and pre-registered protocol audit BEFORE blind seeds."""
    BLIND_OUT_DIR.mkdir(parents=True, exist_ok=True)
    ok0, drifted0 = verify_manifest_unchanged()
    if not ok0:
        raise RuntimeError(f"Task 0 frozen manifest drifted: {drifted0}")

    # Confirm default blind-seed guard rejects 8001..8010 strictly
    guard_blocks = True
    for bsd in BLIND_SEEDS_ALL:
        try:
            assert_adaptive_non_blind(bsd)
            guard_blocks = False
        except PermissionError:
            pass
    if not guard_blocks:
        raise RuntimeError("Default assert_adaptive_non_blind guard failed to block 8001..8010!")

    # Confirm ZERO historical blind seed contamination in out/cpsa_adaptive_traffic or out/ea_cpsipp_closure
    contaminated: list[str] = []
    for base_d in (ADAPTIVE_OUT_DIR, CLOSURE_OUT_DIR):
        if not base_d.exists():
            continue
        for jf in sorted(base_d.rglob("*.json")):
            if jf.name in ("preblind_gate_report.json", "r1_archive_manifest.json"):
                continue
            txt = jf.read_text(encoding="utf-8", errors="ignore")
            for bsd in BLIND_SEEDS_ALL:
                if f'"seed": {bsd}' in txt or f'"seed":{bsd}' in txt:
                    contaminated.append(f"{jf.name}:{bsd}")
    if contaminated:
        raise RuntimeError(f"Blind holdout seeds already present in prior outputs: {contaminated}")

    # SHA-256 of frozen candidates, safety stack, DLL, and RL weights
    tracked_files = [
        "crates/adaptive_traffic_core/src/lib.rs",
        "crates/adaptive_traffic_core/src/time_varying_sipp.rs",
        "crates/adaptive_traffic_core/src/ffi.rs",
        "crates/adaptive_traffic_core/target/release/adaptive_traffic_core.dll",
        "experiments/cpsa_adaptive_traffic/rust_engine.py",
        "experiments/cpsa_adaptive_traffic/reproducibility_and_safety.py",
        "experiments/ea_cpsipp_closure/evidence_refresh.py",
        "experiments/ea_cpsipp_closure/ea_cpsipp_attribution.py",
        "experiments/ea_cpsipp_closure/realtime_ea_scale.py",
        "experiments/ea_cpsipp_closure/genuine_rl_discovery.py",
        "experiments/ea_cpsipp_closure/gazebo_closed_loop_l3b.py",
        "amr_sched/platform/contracts.py",
        "amr_sched/platform/registry.py",
    ]
    source_sha = {rel: _sha256_file(ROOT / rel) for rel in tracked_files if (ROOT / rel).exists()}

    rl_p = CLOSURE_OUT_DIR / "models" / "genuine_closure_rl_bundle.pkl"
    if not rl_p.exists():
        raise FileNotFoundError(f"Frozen RL bundle missing: {rl_p}")
    rl_bytes = rl_p.read_bytes()
    rl_sha = hashlib.sha256(rl_bytes).hexdigest()
    rl_obj = pickle.loads(rl_bytes)
    train_seeds = list(rl_obj.get("training_audit", {}).get("train_seeds", []))
    if any(s in FORBIDDEN_BLIND_SEEDS for s in train_seeds):
        raise RuntimeError(f"RL training seeds overlap blind seeds: {train_seeds}")

    parity = run_stepwise_differential_audit()
    adv = run_adversarial_shield_regression()
    if not (parity.get("exact_parity_ok") and adv.get("hardened_safe")):
        raise RuntimeError(f"Pre-unseal safety/parity audit failed: parity={parity}, adv={adv}")

    protocol = {
        "program": "IF-EA-CPSIPP-FINAL-CONFIRMATION-AND-RAWSIMO-01",
        "phase": "I.1_PRE_UNSEAL_AUDIT",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "task0_manifest_intact": ok0,
        "task0_drifted": drifted0,
        "default_blind_guard_enforced": guard_blocks,
        "historical_blind_contamination": contaminated,
        "rl_bundle_path": str(rl_p.relative_to(ROOT)).replace("\\", "/"),
        "rl_bundle_sha256": rl_sha,
        "rl_train_seeds": train_seeds,
        "source_sha256": source_sha,
        "stepwise_parity": parity,
        "adversarial_shield": adv,
        "frozen_comparison_set": {
            "continuous_arms": list(CONTINUOUS_ARMS),
            "discrete_arms": list(DISCRETE_ARMS),
            "deterministic_arms": list(DET_ARMS),
            "rl_arms": list(RL_ARMS),
        },
        "pre_registered_protocol": {
            "blind_seeds": list(BLIND_SEEDS_ALL),
            "rt_blind_seeds": list(RT_BLIND_SEEDS),
            "continuous_scenarios": list(CONT_SCENARIOS),
            "regimes": ["U0_Clean", "U3_ServiceCV0.8", "U5_Coupled"],
            "primary_metric": "comp_rate",
            "secondary_metrics": [
                "throughput_per_min",
                "incomplete_tasks",
                "mean_flow_s",
                "wait_s",
                "stalled_s",
                "min_clear_m",
                "shield_interventions",
                "exp_per_call",
                "lat_p50_p95_p99_max_ms",
                "anytime_cut_rate",
                "real_time_mult",
            ],
            "rl_decision_gate": "relative_comp_gain_pct >= 3.0 vs strongest fair deterministic baseline AND all_zero_col == True",
            "mandatory_safety_gate": "all_zero_col == True (M_sub=5 swept kinematics AND Gazebo ODE 0/0/0 contacts)",
            "historical_u5_note": "Prior -0.0087m U5 outlier retained honestly as UNREPRODUCED_IN_114_PHS_SWEEP",
        },
    }
    (BLIND_OUT_DIR / "pre_registered_protocol.json").write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    return protocol


def _blind_cont_worker(args: tuple[str, str, UncertaintySpec, int, str]) -> dict[str, Any]:
    sc, arm, spec, sd, bpath = args
    with pathlib.Path(bpath).open("rb") as f:
        bundle = pickle.load(f)
    mp, nr, nt, hz, ekw = build_step6_scenario(sc)
    exo = _build_blind_exogenous_trajectory(sc, spec, sd, nr, nt, hz, ekw.get("disturb_slow_prob", 0.16), UNSEAL_AUTH_TOKEN)
    t0 = time.perf_counter()
    sim = UnifiedBlindEvalSim(
        mp, arm, spec, exo, rl_bundle=bundle, collect_rollouts=False,
        n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, max_expansions=4500, **ekw,
    )
    res = sim.run_episode(sim.build_controller(), controller_name=f"Blind_{arm}")
    mc = min(sim._min_clear_samples) if sim._min_clear_samples else res.mean_min_clear_m
    mean_flow = sum(sim._flow_times_s) / len(sim._flow_times_s) if sim._flow_times_s else hz
    due_misses = sum(1 for tk in list(sim.pending) + list(sim.ready) if getattr(tk, "due_s", 1e9) < sim.t_s)
    due_misses += sum(1 for r in sim.robots.values() if r.cur_task is not None and getattr(r.cur_task, "due_s", 1e9) < sim.t_s)
    lats = sim.per_call_lat_ms
    return {
        "regime": spec.name,
        "scenario": sc,
        "arm": arm,
        "seed": sd,
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "completed_tasks": int(res.completed_tasks),
        "incomplete_tasks": int(res.n_tasks - res.completed_tasks),
        "throughput_per_min": round(60.0 * float(res.completed_tasks) / max(1.0, hz), 2),
        "mean_flow_s": round(float(mean_flow), 2),
        "wait_s": round(sim._wait_steps * DT_MICRO, 1),
        "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
        "zero_col": bool(res.zero_collisions),
        "wall_col": int(res.wall_collisions),
        "peer_col": int(res.peer_collisions),
        "intr_col": int(res.intruder_collisions),
        "min_clear_m": round(float(mc), 4),
        "shield_interventions": int(res.shield_interventions),
        "plan_calls": int(sim.plan_calls_total),
        "exp_per_call": round(sim.expansions_total / max(1, sim.plan_calls_total), 1),
        "search_ms": round(sim.search_ns_total / 1e6, 1),
        "lat_p95_ms": _pct_loc(lats, 0.95),
        "anytime_cut_rate": round(sim.anytime_cuts / max(1, sim.plan_calls_total), 4),
        "due_misses": int(due_misses),
        "rl_calls": int(sim.rl_calls),
        "wall_s": round(time.perf_counter() - t0, 2),
    }


def _blind_disc_worker(args: tuple[str, str, int, int, int]) -> dict[str, Any]:
    mname, map_name, n_agvs, horizon, sd = args
    sp = CLOSURE_MECHS[mname]
    grid = build_official_trc_map("B") if map_name == "Official_Map_B" else build_scale_a_warehouse_80x60()
    init_pos, reqs = generate_lifelong_requests(grid, n_agvs, n_requests=max(600, n_agvs * 8), seed=sd)
    t0, c0 = time.perf_counter(), time.process_time()
    agv_ids = sorted(init_pos.keys())
    pos = dict(init_pos)
    phase = {a: "idle" for a in agv_ids}
    cur_req: dict[str, tuple[str, str, str, int] | None] = {a: None for a in agv_ids}
    traces: dict[str, dict[int, str]] = {a: {0: pos[a]} for a in agv_ids}
    task_q: deque[tuple[str, str, str]] = deque(reqs)
    plan_h = int(horizon) + 220
    ctx = RustAdaptiveContext(grid.network, max_speed=1.0, dt=1.0, spatial_radius_l=int(sp["L"]), temporal_radius_t=int(sp["T"]), slot_delta=3, max_horizon=plan_h + 10)
    res_mirror = RustReservationTable.fast()
    plan_steps: dict[str, dict[int, str]] = {a: {0: pos[a]} for a in agv_ids}
    plan_end_t: dict[str, int] = {a: 0 for a in agv_ids}
    for aid in agv_ids:
        iv0 = Interval(0, plan_h)
        ctx.reserve_node(pos[aid], iv0, aid)
        res_mirror.reserve_node(pos[aid], iv0, aid)

    completed, total_exp, plan_calls = 0, 0, 0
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
            if sp["static_ltm"]:
                w_list = [(u, v, min(48, int(round(4.0 * (0.6 * ctx.slot_phi(v, t) + 0.4 * ctx.slot_phi(v, t + 4)))))) for u, v in grid.network.edges if (0.6 * ctx.slot_phi(v, t) + 0.4 * ctx.slot_phi(v, t + 4)) > 0.15]
                ctx.set_traffic_weights_indexed(w_list, cutoff_step=t + 24)
            for aid, _ in need_plan:
                ctx.release_agv(aid)
                res_mirror.release_all(aid)
                iv_h = Interval(t, min(plan_h, t + 1))
                ctx.reserve_node(pos[aid], iv_h, aid)
                res_mirror.reserve_node(pos[aid], iv_h, aid)
            goal_map = dict(need_plan)
            order = sorted(goal_map.keys(), key=lambda a: (abs(GridMapSpec.parse_cell_id(pos[a])[0] - GridMapSpec.parse_cell_id(goal_map[a])[0]) + abs(GridMapSpec.parse_cell_id(pos[a])[1] - GridMapSpec.parse_cell_id(goal_map[a])[1]) - 0.25 * (t - cur_req[a][3] if cur_req[a] else 0) - 4.0 * ctx.slot_phi(pos[a], t), a))
            for aid in order:
                p1 = ctx.plan_leg(pos[aid], goal_map[aid], t, aid, min(plan_h, t + 180), mode=int(sp["mode"]), alpha=1.0, beta=float(sp["beta"]), gamma_cps=float(sp["gamma"]), gamma_exec=0.0, time_varying=bool(sp["tv"]), use_exec=False, multi_dep_k=int(sp["k"]), pareto_labels=int(sp["pareto"]), bottleneck_boost=1.0, goal_park_steps=2, max_expansions=3500, exact_wait_dom=bool(sp.get("exact_wait", False)), event_driven_dep=True, adaptive_k=False)
                plan_calls += 1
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
    return {"map_name": map_name, "mech": mname, "seed": sd, "completed": completed, "exp_per_call": round(total_exp / max(1, plan_calls), 1), "cpu_s": round(time.process_time() - c0, 2), "wall_s": round(time.perf_counter() - t0, 2), "zero_conflicts": bool(safe_ok)}


def _blind_rt_worker(args: tuple[str, int, float, int]) -> dict[str, Any]:
    mech, nr, hz, sd = args
    mp = build_scale_b_continuous_map(nr) if nr <= 150 else lift_movingai_to_metric_map(build_scale_b_warehouse_120x80(), cell_m=2.6, half_width_m=1.40)
    nt = max(16, nr * 2)
    sp = UncertaintySpec("U0_Clean", "U0")
    exo = _build_blind_exogenous_trajectory(f"ScaleB_{nr}", sp, sd, nr, nt, hz, 0.16, UNSEAL_AUTH_TOKEN)
    t0, c0 = time.perf_counter(), time.process_time()
    sim = RealtimeEACPSIPPSim(
        mp, mech, sp, exo, deadline_us=12_000, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd,
        disturb_slow_prob=0.16, obs_noise_pos_m=0.06, reservation_lag_s=0.4, robust_safety=True, max_expansions=3200,
    )
    res = sim.run_episode(sim.build_controller(), controller_name=f"BlindRT_{mech}_{nr}")
    wall_s = time.perf_counter() - t0
    min_cl = min(sim._min_clear_samples) if sim._min_clear_samples else res.mean_min_clear_m
    lats = sim.per_call_lat_ms
    overdue_open = sum(1 for tk in list(sim.pending) + list(sim.ready) if getattr(tk, "due_s", 1e9) < sim.t_s)
    overdue_open += sum(1 for r in sim.robots.values() if r.cur_task is not None and getattr(r.cur_task, "due_s", 1e9) < sim.t_s)
    return {
        "mech": mech,
        "n_robots": nr,
        "horizon_s": hz,
        "seed": sd,
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "throughput_per_min": round(60.0 * float(res.completed_tasks) / max(1.0, hz), 2),
        "backlog_end": len(sim.pending) + len(sim.ready) + sum(1 for r in sim.robots.values() if r.phase != "idle"),
        "due_misses": int(overdue_open),
        "zero_collisions": bool(res.zero_collisions),
        "min_clear_m": round(float(min_cl), 4),
        "shield_interventions": int(res.shield_interventions),
        "anytime_cut_rate": round(sim.anytime_cuts / max(1, sim.plan_calls_total), 4),
        "lat_p50_ms": _pct_loc(lats, 0.50),
        "lat_p95_ms": _pct_loc(lats, 0.95),
        "lat_p99_ms": _pct_loc(lats, 0.99),
        "lat_max_ms": round(max(lats, default=0.0), 2),
        "search_s": round(sim.search_ns_total / 1e9, 2),
        "wall_s": round(wall_s, 2),
        "real_time_mult": round(hz / max(0.01, wall_s), 3),
        "peak_rss_mb": get_peak_rss_mb(),
    }


def _run_blind_gazebo_rl_motor_probe(rl_bundle: dict[str, Any]) -> list[dict[str, Any]]:
    """Verify genuine RL (`actor_e` SafeSpeedGate_PPO + `actor_a`) physically modulates Gazebo L3b ODE wheel velocities."""
    from experiments.ea_cpsipp_closure.gazebo_closed_loop_l3b import _win_to_wsl, run_l3b_gazebo_episode

    gz_dir = CLOSURE_OUT_DIR / "gazebo_l3b"
    so_p = gz_dir / "libamr_closed_loop_plugin.so"
    relay_p = gz_dir / "wsl_gz_relay.py"
    if not (so_p.exists() and relay_p.exists()):
        return []
    rows = []
    for sc in ("GZ_Dynamic_Intruder", "GZ_Delay_Service_Cascade"):
        for arm in ("Orig_SIPP", "EA_CPSIPP_Det", "EA_CPSIPP_RL"):
            rows.append(run_l3b_gazebo_episode(gz_dir, _win_to_wsl(relay_p), _win_to_wsl(so_p), sc, arm, rl_bundle))
    return rows


def run_single_shot_blind_suite(protocol: dict[str, Any]) -> None:
    """Phase I.2-I.3: Execute the frozen comparison suite across ALL blind seeds 8001..8010 strictly ONCE."""
    t0 = time.perf_counter()
    rl_p = ROOT / protocol["rl_bundle_path"]
    rl_bundle = pickle.loads(rl_p.read_bytes())

    print("=== [Phase I.2] Executing Single-Shot Blind Holdout `8001..8010` (13 Frozen Arms) ===", flush=True)
    regimes = (
        UncertaintySpec("U0_Clean", "U0"),
        UncertaintySpec("U3_ServiceCV0.8", "U3", service_mean_s=3.0, service_cv=0.8),
        UncertaintySpec("U5_Coupled", "U5", heterogeneous=True, info_delay_s=0.8, cmd_delay_s=0.4, service_mean_s=2.8, service_cv=0.6),
    )

    # 1. Discrete cohort: MapB (10 seeds) + ScaleA 400 (3 seeds)
    disc_jobs = [(m, "Official_Map_B", 80, 400, sd) for m in DISCRETE_ARMS for sd in BLIND_SEEDS_ALL]
    disc_jobs += [(m, "ScaleA_Warehouse_80x60", 400, 400, sd) for m in DISCRETE_ARMS for sd in RT_BLIND_SEEDS]
    disc_rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=6) as pool:
        for f in as_completed([pool.submit(_blind_disc_worker, j) for j in disc_jobs]):
            disc_rows.append(f.result())
    print(f"  Discrete blind runs completed: {len(disc_rows)}/{len(disc_jobs)} (ZeroConf={all(r['zero_conflicts'] for r in disc_rows)})", flush=True)

    # 2. Continuous physical cohort: 4 unseen topologies x 3 regimes x 10 blind seeds x 13 arms = 1,560 paired episodes
    cont_jobs = [(sc, arm, sp, sd, str(rl_p)) for sp in regimes for sc in CONT_SCENARIOS for sd in BLIND_SEEDS_ALL for arm in CONTINUOUS_ARMS]
    cont_rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=6) as pool:
        for f in as_completed([pool.submit(_blind_cont_worker, j) for j in cont_jobs]):
            cont_rows.append(f.result())
    print(f"  Continuous blind runs completed: {len(cont_rows)}/{len(cont_jobs)} (ZeroCol={all(r['zero_col'] for r in cont_rows)})", flush=True)

    # 3. Sustained N=100 (160s) RT check on blind seeds 8001..8003
    rt_jobs = [(m, 100, 160.0, sd) for m in ("S0_Orig_SIPP", "H3_TV_SIPP_Pareto", "H4b_FilteredExec") for sd in RT_BLIND_SEEDS]
    rt_rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=6) as pool:
        for f in as_completed([pool.submit(_blind_rt_worker, j) for j in rt_jobs]):
            rt_rows.append(f.result())
    print(f"  Sustained RT N=100 blind runs completed: {len(rt_rows)}/{len(rt_jobs)} (ZeroCol={all(r['zero_collisions'] for r in rt_rows)})", flush=True)

    # 4. Gazebo L3b quick verification on frozen plugin
    gz_rows = _run_blind_gazebo_rl_motor_probe(rl_bundle)

    # Aggregations, paired comparisons, failure enumeration, 3% RL gate evaluation
    summary: dict[str, dict[str, Any]] = {}
    paired_mech: dict[str, dict[str, Any]] = {}
    paired_rl: dict[str, dict[str, Any]] = {}
    best_det_by_regime: dict[str, str] = {}
    rl_gate_by_regime: dict[str, dict[str, Any]] = {}

    for sp in regimes:
        summary[sp.name] = {}
        for arm in CONTINUOUS_ARMS:
            sub = [r for r in cont_rows if r["regime"] == sp.name and r["arm"] == arm]
            n = max(1, len(sub))
            summary[sp.name][arm] = {
                "n": len(sub),
                "comp_rate_mean": round(sum(r["comp_rate"] for r in sub) / n, 4),
                "incomplete_mean": round(sum(r["incomplete_tasks"] for r in sub) / n, 2),
                "throughput_mean": round(sum(r["throughput_per_min"] for r in sub) / n, 2),
                "mean_flow_s": round(sum(r["mean_flow_s"] for r in sub) / n, 2),
                "wait_s_mean": round(sum(r["wait_s"] for r in sub) / n, 1),
                "stalled_s_mean": round(sum(r["stalled_s"] for r in sub) / n, 1),
                "min_clear_m_worst": round(min(r["min_clear_m"] for r in sub), 4),
                "shield_int_mean": round(sum(r["shield_interventions"] for r in sub) / n, 1),
                "exp_per_call_mean": round(sum(r["exp_per_call"] for r in sub) / n, 1),
                "search_ms_mean": round(sum(r["search_ms"] for r in sub) / n, 1),
                "due_misses_mean": round(sum(r["due_misses"] for r in sub) / n, 2),
                "all_zero_col": all(r["zero_col"] for r in sub),
            }

        def _pair(a1: str, a0: str) -> dict[str, Any]:
            v1 = [r["comp_rate"] for r in sorted((x for x in cont_rows if x["regime"] == sp.name and x["arm"] == a1), key=lambda z: (z["scenario"], z["seed"]))]
            v0 = [r["comp_rate"] for r in sorted((x for x in cont_rows if x["regime"] == sp.name and x["arm"] == a0), key=lambda z: (z["scenario"], z["seed"]))]
            return _paired_stats(v1, v0)

        paired_mech[sp.name] = {
            "H3_vs_S0": _pair("H3_TV_SIPP_Pareto", "S0_Orig_SIPP"),
            "H3_vs_H0": _pair("H3_TV_SIPP_Pareto", "H0_StaticLTM_SIPP"),
            "H4b_vs_S0": _pair("H4b_FilteredExec", "S0_Orig_SIPP"),
            "H4b_vs_H4Raw": _pair("H4b_FilteredExec", "H4_EA_CPSIPP_Full"),
            "H4b_vs_NoCone": _pair("H4b_FilteredExec", "H4b_NoCone"),
            "H4b_vs_C1": _pair("H4b_FilteredExec", "C1_CPSAStar_L1T1"),
            "DetAdaptive_vs_H4b": _pair("Det_Adaptive_Mode_Rule", "H4b_FilteredExec"),
        }

        best_det = max(DET_ARMS, key=lambda d: summary[sp.name][d]["comp_rate_mean"])
        best_det_by_regime[sp.name] = best_det
        best_comp = summary[sp.name][best_det]["comp_rate_mean"]
        paired_rl[sp.name] = {}
        rl_gate_by_regime[sp.name] = {}
        for r_arm in RL_ARMS:
            st = _pair(r_arm, best_det)
            paired_rl[sp.name][f"{r_arm}_vs_{best_det}"] = st
            rc = summary[sp.name][r_arm]["comp_rate_mean"]
            rel_pct = 100.0 * (rc - best_comp) / max(1e-9, best_comp)
            zc = summary[sp.name][r_arm]["all_zero_col"]
            rl_gate_by_regime[sp.name][r_arm] = {
                "vs_best_det": best_det,
                "rl_comp": rc,
                "best_det_comp": best_comp,
                "abs_diff": round(st["mean_diff"], 4),
                "ci95": st["ci95"],
                "rel_gain_pct": round(rel_pct, 2),
                "zero_col": zc,
                "meets_3pct_and_safe": bool(rel_pct >= 3.0 and zc),
            }

    failures = [
        {"regime": r["regime"], "scenario": r["scenario"], "arm": r["arm"], "seed": r["seed"], "zero_col": r["zero_col"], "min_clear_m": r["min_clear_m"], "comp_rate": r["comp_rate"]}
        for r in cont_rows
        if (not r["zero_col"]) or r["comp_rate"] < 0.25
    ]

    overall_zero_col = all(r["zero_col"] for r in cont_rows) and all(r["zero_collisions"] for r in rt_rows) and all(r["zero_conflicts"] for r in disc_rows)
    any_rl_passes_3pct = any(v["meets_3pct_and_safe"] for reg in rl_gate_by_regime.values() for v in reg.values())
    verdict = {
        "wall_s": round(time.perf_counter() - t0, 2),
        "peak_rss_mb": get_peak_rss_mb(),
        "blind_seeds": list(BLIND_SEEDS_ALL),
        "overall_safety_zero_col": overall_zero_col,
        "historical_u5_status": "UNREPRODUCED_IN_114_PHS_SWEEP",
        "best_det_by_regime": best_det_by_regime,
        "rl_3pct_gate_passed_anywhere": any_rl_passes_3pct,
        "rl_final_verdict": "RL_PROVED_3PCT_ADVANTAGE" if any_rl_passes_3pct else "DET_STRONGEST_RL_POSITIVE_EXPLORE_BELOW_3PCT_GATE",
        "n100_rt_ea_mean_mult": round(sum(r["real_time_mult"] for r in rt_rows if r["mech"] != "S0_Orig_SIPP") / max(1, sum(1 for r in rt_rows if r["mech"] != "S0_Orig_SIPP")), 2),
        "n_failures_listed": len(failures),
    }

    payload = {
        "protocol_ref": protocol,
        "verdict": verdict,
        "discrete": disc_rows,
        "summary": summary,
        "paired_mech": paired_mech,
        "paired_rl": paired_rl,
        "rl_gate_by_regime": rl_gate_by_regime,
        "rt_n100_160s": rt_rows,
        "gazebo_l3b_probe": gz_rows,
        "failures": failures,
        "continuous": cont_rows,
    }
    (BLIND_OUT_DIR / "blind_confirmation_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Phase I: Final Single-Shot Blind Confirmation (`8001–8010`)",
        "",
        f"> **Task 0 Frozen**: `True` | **RL SHA-256**: `{protocol['rl_bundle_sha256'][:16]}` | **ZeroCol Overall**: `{overall_zero_col}` | **RL 3% Gate**: `{verdict['rl_final_verdict']}` | **Wall**: `{verdict['wall_s']} s`",
        "",
        "## 一、离散盲测对比（`Official_Map_B` 80×10 seeds / `ScaleA_80x60` 400×3 seeds）",
        "| 地图 | 算法 | 完单均值 | 扩展/次 | CPU (s) | ZeroConf |",
        "|---|---|---:|---:|---:|:---:|",
    ]
    for mp_n in ("Official_Map_B", "ScaleA_Warehouse_80x60"):
        for m in DISCRETE_ARMS:
            sub = [r for r in disc_rows if r["map_name"] == mp_n and r["mech"] == m]
            if sub:
                md.append(f"| `{mp_n}` | `{m}` | **{sum(r['completed'] for r in sub)/len(sub):.1f}** | {sum(r['exp_per_call'] for r in sub)/len(sub):.1f} | {sum(r['cpu_s'] for r in sub)/len(sub):.2f} | `{all(r['zero_conflicts'] for r in sub)}` |")

    md.extend([
        "",
        "## 二、连续物理 13 臂全量盲测结果（4 拓扑 × 10 盲测种子 `8001–8010` = 40 局/工况/臂，共 1,560 局）",
        "| 工况 | 算法 | 完工率 | 吞吐(/min) | 未完 | 流逝(s) | 等待(s) | 停滞(s) | 最差净空(m) | 护盾 | 扩展/次 | 搜索(ms) | ZeroCol |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|:---:|",
    ])
    for sp in regimes:
        for arm in CONTINUOUS_ARMS:
            s = summary[sp.name][arm]
            md.append(
                f"| `{sp.name}` | `{arm}` | **{100*s['comp_rate_mean']:.2f}%** | {s['throughput_mean']:.2f} | {s['incomplete_mean']:.2f} | "
                f"{s['mean_flow_s']:.1f} | {s['wait_s_mean']:.1f} | {s['stalled_s_mean']:.1f} | {s['min_clear_m_worst']:.4f} | "
                f"{s['shield_int_mean']:.1f} | {s['exp_per_call_mean']:.1f} | {s['search_ms_mean']:.1f} | `{s['all_zero_col']}` |"
            )

    md.extend(["", "## 三、确定性核心机理配对检验（盲测 `8001–8010` 绝对完工率差与 95% CI）"])
    for sp in regimes:
        md.append(f"- **`{sp.name}`**: " + " | ".join(f"`{k}`: `{v['mean_diff']:+.4f} {v['ci95']}`" for k, v in paired_mech[sp.name].items()))

    md.extend(["", "## 四、RL 预注册 `3%` 相对门槛与安全门裁决（相对每工况最强确定性基线 `best_det`）"])
    for sp in regimes:
        bd = best_det_by_regime[sp.name]
        md.append(f"### `{sp.name}` (`best_det={bd}`)")
        for r_arm, g in rl_gate_by_regime[sp.name].items():
            md.append(f"- `{r_arm}`: comp `{100*g['rl_comp']:.2f}%` vs `{100*g['best_det_comp']:.2f}%` | abs `{g['abs_diff']:+.4f} {g['ci95']}` | rel **`{g['rel_gain_pct']:+.2f}%`** | ZeroCol `{g['zero_col']}` | **3% Gate Pass**: `{g['meets_3pct_and_safe']}`")

    md.extend(["", "## 五、持续 160 s `N=100` 实时性盲测（`8001–8003`）", "| 算法 | 完工率 | 吞吐(/min) | P50/P95/P99/Max (ms) | Cut率 | 逾期任务 | 实时倍率 | ZeroCol | PeakRSS |", "|---|---:|---:|---|---:|---:|---:|:---:|---:|"])
    for m in ("S0_Orig_SIPP", "H3_TV_SIPP_Pareto", "H4b_FilteredExec"):
        sub = [r for r in rt_rows if r["mech"] == m]
        if sub:
            md.append(
                f"| `{m}` | {100*sum(r['comp_rate'] for r in sub)/len(sub):.2f}% | {sum(r['throughput_per_min'] for r in sub)/len(sub):.2f} | "
                f"{max(r['lat_p50_ms'] for r in sub):.1f}/{max(r['lat_p95_ms'] for r in sub):.1f}/{max(r['lat_p99_ms'] for r in sub):.1f}/{max(r['lat_max_ms'] for r in sub):.1f} | "
                f"{100*max(r['anytime_cut_rate'] for r in sub):.1f}% | {sum(r['due_misses'] for r in sub)/len(sub):.1f} | "
                f"**{sum(r['real_time_mult'] for r in sub)/len(sub):.2f}x** | `{all(r['zero_collisions'] for r in sub)}` | {max(r['peak_rss_mb'] for r in sub):.1f}MB |"
            )

    md.extend(["", f"## 六、失败/低完工案例与历史 U5 诚实声明", f"- 低完工或碰撞异常记录条数（`ZeroCol=False` 或 `comp_rate < 0.25`）：`{len(failures)}` 条（非零碰撞条数：`{sum(1 for f in failures if not f['zero_col'])}`）。", "- 历史 U5 `-0.0087 m` 碰撞仍严格保持 **`UNREPRODUCED_IN_114_PHS_SWEEP`**（绝不宣称已完成原触发根因复现）。"])
    (BLIND_OUT_DIR / "blind_confirmation_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Final Blind Confirmation -> {BLIND_OUT_DIR / 'blind_confirmation_report.md'}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--audit-only", action="store_true")
    args = parser.parse_args()
    protocol = audit_pre_unseal_consistency()
    print(f"[Phase I.1 Pre-Unseal Audit PASS] Task0={protocol['task0_manifest_intact']} RL_SHA={protocol['rl_bundle_sha256'][:16]} Contamination={len(protocol['historical_blind_contamination'])}", flush=True)
    if not args.audit_only:
        run_single_shot_blind_suite(protocol)


if __name__ == "__main__":
    main()
