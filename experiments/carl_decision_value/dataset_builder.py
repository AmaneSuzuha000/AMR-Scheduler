"""Task 3: Diverse Behavioral Recovery Dataset Construction (Episode/Cluster Isolated).

Collects recovery events from multiple deterministic behavior policies (NOT only
CRN lookahead) across diverse maps and disturbance families, labeling every legal
candidate action with paired H=20s/40s/60s Causal Stochastic MC outcomes (single
60s pass capturing 20s/40s/60s jointly!) and Clairvoyant 40s reference.
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import copy
import json
import pathlib
import random
import sys
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.carl_decision_value import CARL_OUT_DIR, assert_carl_non_blind
from experiments.carl_decision_value.causal_features import extract_causal_feature_dict
from experiments.carl_decision_value.causal_integrity import (
    build_carl_scenario,
    detect_causal_blocked_targets,
    fork_causal_stochastic_snapshot,
)
from experiments.carl_decision_value.strong_recovery_baselines import choose_deterministic_action
from experiments.cpsa_physical_migration.p3_1_recovery_executor import (
    P3_1Config,
    P3_1_PhysicalRecoverySim,
)
from experiments.cpsa_scientific_attribution.recovery_headroom_audit import (
    ACTIONS,
    apply_legal_recovery_action,
    clone_p31_snapshot,
)
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO


def _rollout_multi_horizon(
    sim: P3_1_PhysicalRecoverySim,
    rid: str,
    action: str,
    blk_nd: str,
    peers: list[str],
    *,
    causal_mode: bool,
    n_mc: int,
    branch_base_seed: int,
) -> dict[str, Any]:
    """Single 60s rollout pass per branch recording H=20s, H=40s, H=60s jointly."""
    t0 = time.perf_counter()
    branches = max(1, int(n_mc)) if causal_mode else 1
    max_s = 60.0 if causal_mode else 40.0
    check_steps = {80: "h20", 160: "h40", 240: "h60"} if causal_mode else {160: "h40"}
    max_micro = max(check_steps)

    acc: dict[str, list[dict[str, float]]] = {lbl: [] for lbl in check_steps.values()}
    applied_ok = False
    route_changed = False
    act_dur_s = 0.0

    for b in range(branches):
        cl = (
            fork_causal_stochastic_snapshot(sim, branch_seed=branch_base_seed + b * 7919)
            if causal_mode
            else clone_p31_snapshot(sim)
        )
        cl.rec_cfg = P3_1Config(
            use_bay_spur_lock=cl.rec_cfg.use_bay_spur_lock,
            rq_force_cap1=cl.rec_cfg.rq_force_cap1,
            dw_force_cap1=cl.rec_cfg.dw_force_cap1,
            enable_l2_local_repair=False,
            enable_l3_coop_recovery=False,
        )
        old_nodes = list(cl.robots[rid].route_nodes)
        ok = apply_legal_recovery_action(cl, rid, action, blk_nd, peers, cl.macro_tick)
        if not ok:
            return {
                "legal": False, "applied": False, "route_changed": False, "action_duration_s": 0.0,
                "wall_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "horizons": {},
            }
        applied_ok = True
        if list(cl.robots[rid].route_nodes) != old_nodes:
            route_changed = True
        if b == 0:
            if action == "REORDER":
                act_dur_s = 2.5
            elif action == "SHIFT":
                act_dur_s = 2.6
            elif action in ("REROUTE", "COOPERATE"):
                ts = cl._route_times_sec.get(rid, [])
                act_dur_s = max(0.0, float(ts[-1] - cl.t_s)) if ts else 2.6

        base_comp = cl.completed_tasks
        base_col = cl.wall_collisions + cl.peer_collisions + cl.intruder_collisions
        base_stall = cl.total_stalled_micro_steps
        ctrl = cl.build_controller()
        done_early = False
        for mk in range(1, max_micro + 1):
            if not done_early:
                done_early = cl.step(ctrl, controller_name=f"DS_{action}")
            if mk in check_steps:
                lbl = check_steps[mk]
                d_col = (cl.wall_collisions + cl.peer_collisions + cl.intruder_collisions) - base_col
                d_comp = int(cl.completed_tasks - base_comp)
                d_stall_s = float((cl.total_stalled_micro_steps - base_stall) * DT_MICRO)
                rem_sum = float(sum(cl.remaining_route_dist_m(cl.robots[r]) for r in cl.robot_ids))
                sc = 100.0 * float(d_comp) - 0.5 * d_stall_s - 0.1 * rem_sum - 10000.0 * float(d_col)
                acc[lbl].append({
                    "cost": -sc,
                    "score": sc,
                    "delta_comp": float(d_comp),
                    "delta_stall_s": d_stall_s,
                    "rem_dist_m": rem_sum,
                    "safe": 1.0 if d_col == 0 else 0.0,
                })

    horizons_out: dict[str, Any] = {}
    for lbl, recs in acc.items():
        costs = [r["cost"] for r in recs]
        mean_c = sum(costs) / len(costs)
        std_c = (sum((c - mean_c) ** 2 for c in costs) / len(costs)) ** 0.5
        horizons_out[lbl] = {
            "cost": round(float(mean_c), 3),
            "cost_std": round(float(std_c), 3),
            "delta_comp": round(sum(r["delta_comp"] for r in recs) / len(recs), 3),
            "delta_stall_s": round(sum(r["delta_stall_s"] for r in recs) / len(recs), 2),
            "rem_dist_m": round(sum(r["rem_dist_m"] for r in recs) / len(recs), 2),
            "safe": all(r["safe"] > 0.5 for r in recs),
        }
    return {
        "legal": True,
        "applied": applied_ok,
        "route_changed": route_changed,
        "action_duration_s": round(act_dur_s, 2),
        "wall_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "horizons": horizons_out,
    }


def _collect_episode_events_worker(job: dict[str, Any]) -> list[dict[str, Any]]:
    split = job["split"]
    sc = job["scenario"]
    sd = assert_carl_non_blind(int(job["seed"]))
    beh_pol = job["behavior_policy"]
    max_ev = int(job["max_events"])

    mp, nr, nt, hz, ekw = build_carl_scenario(sc)
    dist_family = (
        f"slow{ekw.get('disturb_slow_prob', 0.0):.2f}_"
        f"intr{ekw.get('n_intruders', 0)}_"
        f"drop{ekw.get('reservation_dropout', 0.0):.2f}"
    )
    episode_id = f"{split}__{sc}__{beh_pol}__s{sd}"
    cluster_id = f"{sc}__s{sd}"

    sim = P3_1_PhysicalRecoverySim(
        mp,
        P3_1Config(use_bay_spur_lock=True, rq_force_cap1=False, dw_force_cap1=True, enable_l2_local_repair=False, enable_l3_coop_recovery=False),
        n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw,
    )
    ctrl = sim.build_controller()
    sim.reset()
    beh_rng = random.Random((sd * 7919 + hash(beh_pol)) & 0x7FFFFFFF)

    collected: list[dict[str, Any]] = []
    stall_req = int(round(sim.rec_cfg.stall_trigger_s / DT_MICRO))
    micro_k = 0
    ev_idx = 0

    while sim.t_s < hz:
        # Mirror P3_1 macro recovery entry cleanly at macro ticks (`micro_k % macro_steps_per_tick == 0`)
        if sim.micro_step % sim.macro_steps_per_tick == 0:
            t_tick = sim.macro_tick
            # Finish L3 sidesteps back to goal
            for rid in sim.robot_ids:
                rb = sim.robots[rid]
                if rb.phase != "idle" and rb.cur_task is not None and rb.service_rem_s <= 0.0 and rb.route_nodes:
                    true_goal = rb.cur_task.pickup if rb.phase == "to_pickup" else rb.cur_task.dropoff
                    if rb.route_nodes[-1] != true_goal and rb.route_idx + 1 >= len(rb.route_nodes):
                        sim._plan_robot(rid, true_goal, t_tick)

            for rid in sim.robot_ids:
                rb = sim.robots[rid]
                if rb.phase == "idle" or rb.cur_task is None or rb.service_rem_s > 0.0:
                    continue
                if sim._stall_ticks.get(rid, 0) < stall_req:
                    continue
                if (sim.t_s - sim._last_recovery_t_s.get(rid, -999.0)) < sim.rec_cfg.recovery_cooldown_s:
                    continue
                blk_nd, peers, intr_near = detect_causal_blocked_targets(sim, rid)
                if blk_nd is None or not (intr_near or peers):
                    continue

                feats = extract_causal_feature_dict(sim, rid, blk_nd, peers, intr_near)
                # Record counterfactual outcomes across all legal candidate actions if under episode quota
                if len(collected) < max_ev:
                    has_stoch = (sim.disturb_slow_prob > 1e-6 or sim.obs_noise_pos_m > 1e-6 or bool(sim.intruders))
                    n_mc = 3 if has_stoch else 1
                    br_sd = (sd * 1000003 + micro_k * 131 + ev_idx * 47) & 0x7FFFFFFF
                    causal_map = {}
                    clair_map = {}
                    for act in ACTIONS:
                        causal_map[act] = _rollout_multi_horizon(
                            sim, rid, act, blk_nd, peers, causal_mode=True, n_mc=n_mc, branch_base_seed=br_sd,
                        )
                        clair_map[act] = _rollout_multi_horizon(
                            sim, rid, act, blk_nd, peers, causal_mode=False, n_mc=1, branch_base_seed=br_sd,
                        )
                    rec = {
                        "episode_id": episode_id,
                        "cluster_id": cluster_id,
                        "split": split,
                        "scenario": sc,
                        "seed": sd,
                        "behavior_policy": beh_pol,
                        "disturbance_family": dist_family,
                        "event_idx": ev_idx,
                        "t_s": round(float(sim.t_s), 2),
                        "rid": rid,
                        "features": feats,
                        "legal_mask": {a: bool(causal_map[a]["legal"]) for a in ACTIONS},
                        "causal_mc": causal_map,
                        "clairvoyant_40s": {a: clair_map[a]["horizons"].get("h40", {}) for a in ACTIONS if clair_map[a]["legal"]},
                        "disturbance_stream_id": f"sim_seed_{sd}",
                        "behavior_chosen_action": None,
                        "post_stall_delta_s": None,
                        "next_same_robot_event_dt_s": None,
                    }
                    # Execute behavior policy cleanly to advance trajectory
                    chosen_act = "KEEP"
                    if beh_pol == "Causal_EpsMix":
                        if beh_rng.random() < 0.35:
                            shuffled = list(ACTIONS)
                            beh_rng.shuffle(shuffled)
                            for cand_a in shuffled:
                                if causal_map[cand_a]["legal"] and apply_legal_recovery_action(sim, rid, cand_a, blk_nd, peers, t_tick):
                                    chosen_act = cand_a
                                    break
                        else:
                            if apply_legal_recovery_action(sim, rid, "REROUTE", blk_nd, peers, t_tick):
                                chosen_act = "REROUTE"
                            elif apply_legal_recovery_action(sim, rid, "COOPERATE", blk_nd, peers, t_tick):
                                chosen_act = "COOPERATE"
                    else:
                        if choose_deterministic_action(beh_pol, sim, rid, blk_nd, peers, intr_near, feats, t_tick):
                            chosen_act = beh_pol
                    if chosen_act == "KEEP":
                        sim._last_recovery_t_s[rid] = sim.t_s
                    rec["behavior_chosen_action"] = chosen_act
                    rec["_start_stall_s"] = sim.total_stalled_micro_steps * DT_MICRO
                    collected.append(rec)
                    ev_idx += 1
                else:
                    if beh_pol == "Causal_EpsMix":
                        if not apply_legal_recovery_action(sim, rid, "REROUTE", blk_nd, peers, t_tick):
                            sim._last_recovery_t_s[rid] = sim.t_s
                    else:
                        if not choose_deterministic_action(beh_pol, sim, rid, blk_nd, peers, intr_near, feats, t_tick):
                            sim._last_recovery_t_s[rid] = sim.t_s

                # Track inter-event timing for prior events on same robot
                for prev in reversed(collected[:-1]):
                    if prev["rid"] == rid and prev["next_same_robot_event_dt_s"] is None:
                        prev["next_same_robot_event_dt_s"] = round(float(sim.t_s) - prev["t_s"], 2)
                        prev["post_stall_delta_s"] = round(sim.total_stalled_micro_steps * DT_MICRO - prev["_start_stall_s"], 2)
                        break

        if sim.step(ctrl, controller_name=f"Collect_{beh_pol}"):
            break
        micro_k += 1

    end_stall_s = sim.total_stalled_micro_steps * DT_MICRO
    for rec in collected:
        if rec["post_stall_delta_s"] is None:
            rec["post_stall_delta_s"] = round(end_stall_s - rec["_start_stall_s"], 2)
        rec.pop("_start_stall_s", None)
    return collected


def build_dataset(*, expand_if_needed: bool = False) -> dict[str, Any]:
    CARL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()

    # Diverse cluster-isolated schedule (`8001-8010` completely excluded; `Room_24x24` & `Map_B` kept 100% unseen until Dev-Test)
    jobs: list[dict[str, Any]] = []
    train_specs = [
        ("Map_A_Perturbed", [6001, 6002, 6003, 6008, 6009], ["Always_REROUTE", "Progress_Stall_Selector", "Causal_EpsMix"], 8),
        ("Map_A_HeavyPert", [6001, 6002, 6003], ["Always_REROUTE", "Queue_Cone_Prop_Rule", "Causal_EpsMix"], 8),
        ("Occluded_Jct_Intr", [6001, 6002, 6003, 6008, 6009], ["Always_REROUTE", "P3_1_Default", "Queue_Cone_Prop_Rule", "Causal_EpsMix"], 8),
        ("Occluded_Jct_PertIntr", [6001, 6002, 6003, 6008], ["Progress_Stall_Selector", "Queue_Cone_Prop_Rule", "Causal_EpsMix"], 8),
        ("MovingAI_Warehouse_40x40", [6001, 6002, 6008], ["Always_REROUTE", "Progress_Stall_Selector", "Causal_EpsMix"], 8),
    ]
    if expand_if_needed:
        train_specs.append(("Map_A_Clean", [6001, 6002, 6003], ["Always_REROUTE", "Causal_EpsMix"], 6))

    for sc, sds, pols, cap in train_specs:
        for sd in sds:
            for pol in pols:
                jobs.append({"split": "train", "scenario": sc, "seed": sd, "behavior_policy": pol, "max_events": cap})

    val_specs = [
        ("Map_A_Perturbed", [6004], ["Always_REROUTE", "Progress_Stall_Selector", "Causal_EpsMix"], 9),
        ("Map_A_HeavyPert", [6004], ["Queue_Cone_Prop_Rule", "Causal_EpsMix"], 9),
        ("Occluded_Jct_Intr", [6004], ["P3_1_Default", "Causal_EpsMix"], 8),
        ("Occluded_Jct_PertIntr", [6004], ["Always_REROUTE", "Causal_EpsMix"], 8),
        ("MovingAI_Warehouse_40x40", [6003], ["Always_REROUTE", "Causal_EpsMix"], 8),
    ]
    for sc, sds, pols, cap in val_specs:
        for sd in sds:
            for pol in pols:
                jobs.append({"split": "val", "scenario": sc, "seed": sd, "behavior_policy": pol, "max_events": cap})

    dev_test_specs = [
        ("Map_A_Perturbed", [6005, 6006], ["Always_REROUTE", "Queue_Cone_Prop_Rule"], 8),
        ("Map_A_HeavyPert", [6005, 6006], ["Progress_Stall_Selector", "Causal_EpsMix"], 8),
        ("Occluded_Jct_PertIntr", [6005, 6006], ["P3_1_Default", "Causal_EpsMix"], 8),
        ("MovingAI_Room_24x24", [6005, 6006], ["Always_REROUTE", "Causal_EpsMix"], 8),
        ("Map_B_Perturbed", [6005, 6006], ["Always_REROUTE", "Causal_EpsMix"], 8),
    ]
    for sc, sds, pols, cap in dev_test_specs:
        for sd in sds:
            for pol in pols:
                jobs.append({"split": "dev_test", "scenario": sc, "seed": sd, "behavior_policy": pol, "max_events": cap})

    print(f"=== [CARL Task 3] Collecting Multi-Policy Recovery Events ({len(jobs)} episode workers) ===", flush=True)
    events: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=10) as pool:
        for batch in pool.map(_collect_episode_events_worker, jobs):
            events.extend(batch)

    ds_path = CARL_OUT_DIR / "recovery_dataset.jsonl"
    with ds_path.open("w", encoding="utf-8") as f:
        for ev in events:
            f.write(json.dumps(ev) + "\n")

    by_split: dict[str, dict[str, Any]] = {}
    for sp in ("train", "val", "dev_test"):
        sub = [e for e in events if e["split"] == sp]
        by_split[sp] = {
            "n_events": len(sub),
            "n_independent_episodes": len({e["episode_id"] for e in sub}),
            "n_cluster_ids": len({e["cluster_id"] for e in sub}),
            "scenarios": sorted({e["scenario"] for e in sub}),
            "seeds": sorted({e["seed"] for e in sub}),
            "behavior_policies": sorted({e["behavior_policy"] for e in sub}),
        }

    # Verify strict episode & cluster isolation across splits
    ep_sets = {sp: {e["episode_id"] for e in events if e["split"] == sp} for sp in ("train", "val", "dev_test")}
    cl_sets = {sp: {e["cluster_id"] for e in events if e["split"] == sp} for sp in ("train", "val", "dev_test")}
    ep_disjoint = not (ep_sets["train"] & ep_sets["val"]) and not (ep_sets["train"] & ep_sets["dev_test"]) and not (ep_sets["val"] & ep_sets["dev_test"])
    cl_disjoint = not (cl_sets["train"] & cl_sets["val"]) and not (cl_sets["train"] & cl_sets["dev_test"]) and not (cl_sets["val"] & cl_sets["dev_test"])

    # Best action breakdown under causal H=40s
    wins40 = {a: 0 for a in ACTIONS}
    for e in events:
        valid = {a: e["causal_mc"][a]["horizons"]["h40"]["cost"] for a in ACTIONS if e["legal_mask"][a] and e["causal_mc"][a]["horizons"].get("h40", {}).get("safe", False)}
        if valid:
            wins40[min(valid, key=lambda k: valid[k])] += 1

    manifest = {
        "wall_s": round(time.perf_counter() - t_all, 2),
        "total_events": len(events),
        "total_independent_episodes": len({e["episode_id"] for e in events}),
        "total_clusters": len({e["cluster_id"] for e in events}),
        "episode_split_strictly_disjoint": ep_disjoint,
        "cluster_split_strictly_disjoint": cl_disjoint,
        "blind_seeds_touched": False,
        "by_split": by_split,
        "causal_h40_optimal_action_counts": wins40,
    }
    (CARL_OUT_DIR / "recovery_dataset_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    md = [
        "# Task 3: Behavioral Multi-Policy Recovery Dataset Manifest (`IF-CARL-DECISION-VALUE-01`)",
        "",
        f"> 总耗时: `{manifest['wall_s']:.2f} s` · 总恢复事件: **`{len(events)}`** · 独立回合数: **`{manifest['total_independent_episodes']}`** · 独立 `(map, seed)` 簇: **`{manifest['total_clusters']}`**",
        f"> 回合零泄漏隔离: **`{ep_disjoint}`** · `(map, seed)` 簇零泄漏隔离: **`{cl_disjoint}`** · 盲测种子触碰: **`False`**",
        "",
        "## 一、Train / Validation / Held-Out Dev Split 分布",
        "| Split | 事件数 (`n_events`) | 独立回合 (`n_episodes`) | 独立 `(map,seed)` 簇 | 场景集合 | 种子 |",
        "|---|---:|---:|---:|---|---|",
    ]
    for sp in ("train", "val", "dev_test"):
        b = by_split[sp]
        md.append(f"| `{sp}` | {b['n_events']} | {b['n_independent_episodes']} | {b['n_cluster_ids']} | `{', '.join(b['scenarios'])}` | `{b['seeds']}` |")
    md.extend([
        "",
        "## 二、因果反事实多时域最优动作分布 (`Causal_MC H=40s`)",
        f"- `{wins40}`",
    ])
    (CARL_OUT_DIR / "recovery_dataset_manifest.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 3 dataset ({len(events)} events, {manifest['total_independent_episodes']} eps) -> {CARL_OUT_DIR / 'recovery_dataset_manifest.md'}", flush=True)
    return manifest


if __name__ == "__main__":
    build_dataset()
