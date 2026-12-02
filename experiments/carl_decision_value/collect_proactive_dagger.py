"""CARL Round 2 Dataset Extension: Causal Proactive & DAgger Event Collector (Train/Val Only).

Addresses the OOD gap identified in Task 6 (`Occluded_Jct_PertIntr` proactive triggers):
Collects strictly causal counterfactual recovery events on BOTH pre-stall proactive triggers
and post-stall reactive triggers using `Causal_Proactive_Lookahead` & `Causal_Proactive_P31_Det`
strictly across Train `[6001..6003, 6008, 6009]` and Val `[6003, 6004]` clusters.
Dev-Test `[6005..6007]` and Blind `[8001..8010]` are 100% untouched.
"""

from __future__ import annotations

from concurrent.futures import as_completed, ProcessPoolExecutor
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
    rollout_action_outcome,
)
from experiments.carl_decision_value.dataset_builder import _rollout_multi_horizon
from experiments.cpsa_physical_migration.p3_1_recovery_executor import (
    P3_1Config,
    P3_1_PhysicalRecoverySim,
)
from experiments.cpsa_scientific_attribution.recovery_headroom_audit import (
    ACTIONS,
    apply_legal_recovery_action,
)
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO


def _collect_proactive_worker(job: dict[str, Any]) -> list[dict[str, Any]]:
    split = job["split"]
    assert split in ("train", "val"), f"Strictly Train/Val only! Got {split}"
    sc = job["scenario"]
    sd = assert_carl_non_blind(int(job["seed"]))
    beh_pol = job["behavior_policy"]
    max_ev = int(job["max_events"])

    mp, nr, nt, hz, ekw = build_carl_scenario(sc)
    dist_family = f"slow{ekw.get('disturb_slow_prob', 0.0):.2f}_intr{ekw.get('n_intruders', 0)}_drop{ekw.get('reservation_dropout', 0.0):.2f}"
    episode_id = f"{split}__PRO_{sc}__{beh_pol}__s{sd}"
    cluster_id = f"{sc}__s{sd}"

    sim = P3_1_PhysicalRecoverySim(
        mp,
        P3_1Config(use_bay_spur_lock=True, rq_force_cap1=False, dw_force_cap1=True, enable_l2_local_repair=False, enable_l3_coop_recovery=False),
        n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw,
    )
    ctrl = sim.build_controller()
    sim.reset()
    stall_req = int(round(sim.rec_cfg.stall_trigger_s / DT_MICRO))
    collected: list[dict[str, Any]] = []
    micro_k = 0
    ev_idx = 0
    beh_rng = random.Random((sd * 9973 + hash(beh_pol)) & 0x7FFFFFFF)
    last_stall_action: dict[str, tuple[str, float, float]] = {}

    while sim.t_s < hz:
        if sim.micro_step % sim.macro_steps_per_tick == 0:
            t_tick = sim.macro_tick
            for rid in sim.robot_ids:
                rb = sim.robots[rid]
                if rb.phase != "idle" and rb.cur_task is not None and rb.service_rem_s <= 0.0 and rb.route_nodes:
                    true_goal = rb.cur_task.pickup if rb.phase == "to_pickup" else rb.cur_task.dropoff
                    if rb.route_nodes[-1] != true_goal and rb.route_idx + 1 >= len(rb.route_nodes):
                        sim._plan_robot(rid, true_goal, t_tick)

            for rid in sim.robot_ids:
                rb = sim.robots[rid]
                if rb.phase == "idle" or rb.cur_task is None or rb.service_rem_s > 0.0 or not rb.route_nodes:
                    continue
                if (sim.t_s - sim._last_recovery_t_s.get(rid, -999.0)) < sim.rec_cfg.recovery_cooldown_s:
                    continue

                stalled_now = sim._stall_ticks.get(rid, 0) >= stall_req
                blk_nd, peers, intr_near = detect_causal_blocked_targets(sim, rid)
                nxt_nd = blk_nd or (rb.route_nodes[rb.route_idx + 1] if rb.route_idx + 1 < len(rb.route_nodes) else rb.cur_node)
                feats = extract_causal_feature_dict(sim, rid, nxt_nd, peers, intr_near)

                proactive_fire = (
                    not stalled_now
                    and feats["ego_in_bay_spur"] < 0.5
                    and feats["ego_eta_slack_s"] >= 1.5
                    and (feats["cone_conflicts_15s"] >= 2.0 or feats["vis_intr_min_dist"] < 4.5)
                    and feats["detour_alt_deg"] >= 1.0
                )
                reactive_fire = stalled_now and blk_nd is not None and (intr_near or peers)
                if not reactive_fire and not proactive_fire:
                    continue
                if blk_nd is None:
                    continue

                # Non-progress hysteresis check cleanly recorded
                prev_act, px, py = last_stall_action.get(rid, ("", -999.0, -999.0))
                stuck_same_pose = ((rb.x - px) ** 2 + (rb.y - py) ** 2) ** 0.5 < 0.45

                if len(collected) < max_ev:
                    has_stoch = (sim.disturb_slow_prob > 1e-6 or sim.obs_noise_pos_m > 1e-6 or bool(sim.intruders))
                    n_mc = 2 if has_stoch else 1
                    br_sd = (sd * 1000003 + micro_k * 131 + ev_idx * 47) & 0x7FFFFFFF
                    allowed = ACTIONS if reactive_fire else ("KEEP", "SHIFT", "REROUTE")
                    causal_map: dict[str, Any] = {}
                    for act in ACTIONS:
                        if act not in allowed or (stuck_same_pose and act == prev_act and act in ("KEEP", "SHIFT", "REORDER")):
                            causal_map[act] = {"legal": False, "applied": False, "route_changed": False, "action_duration_s": 0.0, "wall_ms": 0.0, "horizons": {}}
                        else:
                            causal_map[act] = _rollout_multi_horizon(
                                sim, rid, act, blk_nd, peers, causal_mode=True, n_mc=n_mc, branch_base_seed=br_sd,
                            )

                    best_c_act = "KEEP"
                    best_sc = -1e18
                    for a in allowed:
                        h40 = causal_map[a].get("horizons", {}).get("h40", {})
                        if causal_map[a]["legal"] and h40.get("safe") and (-float(h40["cost"])) > best_sc:
                            best_sc = -float(h40["cost"])
                            best_c_act = a

                    collected.append({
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
                        "is_proactive_event": bool(proactive_fire),
                        "features": feats,
                        "legal_mask": {a: bool(causal_map[a]["legal"]) for a in ACTIONS},
                        "causal_mc": causal_map,
                        "clairvoyant_40s": {},
                        "disturbance_stream_id": f"sim_seed_{sd}",
                        "behavior_chosen_action": best_c_act,
                        "post_stall_delta_s": 0.0,
                        "next_same_robot_event_dt_s": None,
                    })
                    ev_idx += 1

                    # Advance trajectory via DAgger-like lookahead/rule mix
                    chosen_exec = "KEEP"
                    if beh_pol == "Causal_Proactive_DAgger" or beh_rng.random() < 0.7:
                        if apply_legal_recovery_action(sim, rid, best_c_act, blk_nd, peers, t_tick):
                            chosen_exec = best_c_act
                    else:
                        for cand in (("REROUTE", "COOPERATE") if reactive_fire else ("REROUTE", "SHIFT")):
                            if apply_legal_recovery_action(sim, rid, cand, blk_nd, peers, t_tick):
                                chosen_exec = cand
                                break
                    if chosen_exec == "KEEP":
                        sim._last_recovery_t_s[rid] = sim.t_s
                    last_stall_action[rid] = (chosen_exec, rb.x, rb.y)
                else:
                    if not apply_legal_recovery_action(sim, rid, "REROUTE", blk_nd, peers, t_tick):
                        if not apply_legal_recovery_action(sim, rid, "COOPERATE", blk_nd, peers, t_tick):
                            sim._last_recovery_t_s[rid] = sim.t_s

        if sim.step(ctrl, controller_name=f"ProDAgger_{beh_pol}"):
            break
        micro_k += 1

    return collected


def main() -> None:
    CARL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()

    # Load existing 573 reactive events cleanly (mark `is_proactive_event=False`)
    v1_path = CARL_OUT_DIR / "recovery_dataset.jsonl"
    base_events: list[dict[str, Any]] = []
    with v1_path.open("r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                row = json.loads(line)
                row.setdefault("is_proactive_event", False)
                base_events.append(row)

    # Strictly Train/Val jobs focusing on occluded intersections & heavy perturbations (`Room_24x24` / `Map_B` stay 100% unseen!)
    jobs: list[dict[str, Any]] = []
    train_specs = [
        ("Occluded_Jct_Intr", [6001, 6002, 6003, 6008, 6009], ["Causal_Proactive_DAgger", "Causal_Proactive_P31_Det"], 10),
        ("Occluded_Jct_PertIntr", [6001, 6002, 6003, 6008, 6009], ["Causal_Proactive_DAgger", "Causal_Proactive_P31_Det"], 10),
        ("Map_A_Perturbed", [6001, 6002, 6003, 6008], ["Causal_Proactive_DAgger"], 8),
        ("Map_A_HeavyPert", [6001, 6002, 6003], ["Causal_Proactive_DAgger"], 8),
    ]
    for sc, sds, pols, cap in train_specs:
        for sd in sds:
            for pol in pols:
                jobs.append({"split": "train", "scenario": sc, "seed": sd, "behavior_policy": pol, "max_events": cap})

    val_specs = [
        ("Occluded_Jct_Intr", [6004], ["Causal_Proactive_DAgger"], 10),
        ("Occluded_Jct_PertIntr", [6004], ["Causal_Proactive_DAgger"], 10),
        ("Map_A_HeavyPert", [6004], ["Causal_Proactive_DAgger"], 8),
    ]
    for sc, sds, pols, cap in val_specs:
        for sd in sds:
            for pol in pols:
                jobs.append({"split": "val", "scenario": sc, "seed": sd, "behavior_policy": pol, "max_events": cap})

    print(f"=== [CARL Round 2] Collecting Proactive + DAgger Events ({len(jobs)} Train/Val workers) ===", flush=True)
    pro_events: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=12) as pool:
        futs = [pool.submit(_collect_proactive_worker, j) for j in jobs]
        for fut in as_completed(futs):
            pro_events.extend(fut.result())

    all_events = base_events + pro_events
    v2_path = CARL_OUT_DIR / "recovery_dataset_v2.jsonl"
    with v2_path.open("w", encoding="utf-8") as f:
        for ev in all_events:
            f.write(json.dumps(ev) + "\n")

    n_pro_tr = sum(1 for e in pro_events if e["split"] == "train")
    n_pro_va = sum(1 for e in pro_events if e["split"] == "val")
    summary = {
        "wall_s": round(time.perf_counter() - t0, 2),
        "v1_reactive_events": len(base_events),
        "v2_added_proactive_dagger_events": len(pro_events),
        "v2_added_train": n_pro_tr,
        "v2_added_val": n_pro_va,
        "v2_total_events": len(all_events),
        "dev_test_untouched": True,
        "blind_seeds_touched": False,
    }
    (CARL_OUT_DIR / "recovery_dataset_v2_manifest.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Saved Round 2 dataset ({len(all_events)} total = {len(base_events)} v1 + {len(pro_events)} proactive/DAgger) in {summary['wall_s']}s", flush=True)


if __name__ == "__main__":
    main()
