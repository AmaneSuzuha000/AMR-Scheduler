"""Task 1: KEEP Failure Attribution on Occluded Junction & S1-S3 Evidence Freeze.

Freezes S1-S3 reports/datasets and replays matched student vs causal teacher decisions on
`Occluded_Jct_PertIntr` (seen diagnostics [6005-6007]) to decompose suboptimal KEEP events into
5 mutually-exclusive failure causes:
  1. state_info_gap (blocked by out-of-LOS intruder)
  2. proactive_state_coverage (pre-stall trigger far from reactive training core)
  3. cost_value_learning_bias (predicted KEEP lowest cost despite observable cues & low teacher var)
  4. teacher_label_variance (near-tie or high MC flip between KEEP & alternative)
  5. sequential_coupling (+20s prefers KEEP while +40s prefers non-KEEP intervention)
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
import hashlib
import json
import pathlib
import pickle
import sys
import time
from typing import Any

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.carl_decision_value import CARL_OUT_DIR, assert_carl_non_blind
from experiments.carl_decision_value.action_recovery_window import (
    KeepProgressTracker,
    compute_action_recovery_windows,
)
from experiments.carl_decision_value.causal_features import extract_causal_feature_dict
from experiments.carl_decision_value.causal_integrity import (
    build_carl_scenario,
    detect_causal_blocked_targets,
    rollout_action_outcome,
)
from experiments.carl_decision_value.closed_loop_confirmation import LearnedClosedLoopSim
from experiments.cpsa_scientific_attribution.recovery_headroom_audit import (
    ACTIONS,
    apply_legal_recovery_action,
)
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO


def _sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chk := f.read(65536):
            h.update(chk)
    return h.hexdigest()


def freeze_s1_s3_evidence() -> dict[str, Any]:
    """Seal S1-S3 artifacts into `s1_s3_evidence_manifest.json`."""
    CARL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    targets = [
        "heldout_closed_loop_report.json",
        "recovery_dataset_v2_manifest.json",
        "cost_sensitive_learning_report.json",
        "gate_rl_admission_verdict.json",
        "uncertainty_perturbation_report.json",
        "recoverable_window_audit.json",
    ]
    hashes = {name: _sha256(CARL_OUT_DIR / name) for name in targets if (CARL_OUT_DIR / name).exists()}
    manifest = {"program": "IF-CARL-RECOVERY-WINDOW-SCALE-01", "sealed_s1_s3_files": hashes}
    (CARL_OUT_DIR / "s1_s3_evidence_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def _attribution_worker(args: tuple[str, int, str]) -> list[dict[str, Any]]:
    pol, sd, bundle_path = args
    sd = assert_carl_non_blind(sd)
    with pathlib.Path(bundle_path).open("rb") as f:
        bundle = pickle.load(f)
    mp, nr, nt, hz, ekw = build_carl_scenario("Occluded_Jct_PertIntr")
    sim = LearnedClosedLoopSim(
        mp, pol, bundle=bundle, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw
    )
    ctrl = sim.build_controller()
    sim.reset()
    tracker = KeepProgressTracker()
    stall_req = int(round(sim.rec_cfg.stall_trigger_s / DT_MICRO))
    is_proactive_mode = pol in ("CARL_Proactive_L3_Ranker", "CARL_Proactive_L4_DFL")
    events: list[dict[str, Any]] = []
    max_events_per_ep = 12

    while sim.t_s < hz and sim.completed_tasks < nt:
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
                tracker.notify_motion_progress(rid, float(sim.remaining_route_dist_m(rb)))
                if (sim.t_s - sim._last_recovery_t_s.get(rid, -999.0)) < sim.rec_cfg.recovery_cooldown_s:
                    continue
                stalled_now = sim._stall_ticks.get(rid, 0) >= stall_req
                blk_nd, peers, intr_near = detect_causal_blocked_targets(sim, rid)
                nxt_nd = blk_nd or (rb.route_nodes[rb.route_idx + 1] if rb.route_idx + 1 < len(rb.route_nodes) else rb.cur_node)
                feats = extract_causal_feature_dict(sim, rid, nxt_nd, peers, intr_near)
                proactive_fire = (
                    is_proactive_mode
                    and not stalled_now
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

                scores = sim._score_actions(feats)
                raw_allowed = ACTIONS if reactive_fire else ("KEEP", "SHIFT", "REROUTE")
                order = sorted(raw_allowed, key=lambda a: scores[a], reverse=True)
                chosen = order[0]

                # When student proposes KEEP (or up to cap), evaluate causal teacher + clairvoyant oracle
                if chosen == "KEEP" and len(events) < max_events_per_ep:
                    bs = (sd * 1000003 + sim.micro_step * 131 + len(events) * 37) & 0x7FFFFFFF
                    cf_40: dict[str, dict[str, Any]] = {}
                    for a in raw_allowed:
                        o_c = rollout_action_outcome(sim, rid, a, blk_nd, peers, rollout_s=40.0, causal_mode=True, n_mc=2, branch_base_seed=bs)
                        cf_40[a] = {"cost": round(o_c.cost, 3), "safe": o_c.safe}
                    legal_40 = {a: v["cost"] for a, v in cf_40.items() if v["safe"]}
                    teacher_act = min(legal_40, key=lambda k: legal_40[k]) if legal_40 else "KEEP"
                    regret = round(cf_40["KEEP"]["cost"] - legal_40[teacher_act], 3) if ("KEEP" in cf_40 and teacher_act in legal_40) else 0.0

                    # Short horizon +20s check for sequential coupling & hidden LOS intruder check
                    o_k20 = rollout_action_outcome(sim, rid, "KEEP", blk_nd, peers, rollout_s=20.0, causal_mode=True, n_mc=1, branch_base_seed=bs)
                    o_t20 = rollout_action_outcome(sim, rid, teacher_act, blk_nd, peers, rollout_s=20.0, causal_mode=True, n_mc=1, branch_base_seed=bs)
                    hidden_intr = any(
                        ((intr.x - rb.x) ** 2 + (intr.y - rb.y) ** 2) ** 0.5 <= 6.0
                        and sim.occluded_los
                        and not sim.mmap.has_line_of_sight(rb.x, rb.y, intr.x, intr.y)
                        for intr in sim.intruders
                    )
                    win = compute_action_recovery_windows(sim, rid, blk_nd, peers, feats, tracker)

                    # Mutually exclusive attribution across Research Brain's 5 failure modes
                    if teacher_act == "KEEP" or regret <= 1.5:
                        cause = "justified_or_near_tie_keep"
                    elif hidden_intr and feats["vis_intr_near"] < 0.5:
                        cause = "state_info_gap"
                    elif o_k20.safe and o_t20.safe and (o_k20.cost <= o_t20.cost + 0.5) and regret > 2.5:
                        cause = "sequential_coupling"
                    elif proactive_fire:
                        cause = "proactive_state_coverage"
                    elif abs(cf_40["KEEP"]["cost"] - legal_40[teacher_act]) <= 4.0:
                        cause = "teacher_label_variance"
                    else:
                        cause = "cost_value_learning_bias"

                    events.append({
                        "policy": pol, "seed": sd, "t_s": sim.t_s, "rid": rid,
                        "is_proactive": bool(proactive_fire),
                        "teacher_action": teacher_act,
                        "regret_keep": regret,
                        "consec_keep": int(tracker.consec_keep.get(rid, 0)),
                        "consec_keep_no_prog": int(tracker.consec_keep_no_prog.get(rid, 0)),
                        "n_legal_non_keep": int(win["n_legal_non_keep"]),
                        "pdg_in_wait_cycle": float(win["pdg_in_wait_cycle"]),
                        "w_k_reroute_s": float(win["w_k_reroute_s"]),
                        "cause": cause,
                    })

                applied = "KEEP"
                for cand in order:
                    if apply_legal_recovery_action(sim, rid, cand, blk_nd, peers, t_tick):
                        applied = cand
                        break
                tracker.record_decision(rid, applied, float(feats["rem_dist_m"]), 3)
                sim._last_recovery_t_s[rid] = sim.t_s
        if sim.step(ctrl, controller_name="task1_attr"):
            break
    return events


def main() -> None:
    CARL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    manifest = freeze_s1_s3_evidence()
    bundle_p = str(CARL_OUT_DIR / "models" / "carl_eval_numpy_bundle.pkl")
    if not pathlib.Path(bundle_p).exists():
        bundle_p = str(CARL_OUT_DIR / "models" / "carl_models_bundle.pkl")

    print("=== [Task 1] Freezing S1-S3 Evidence & Attributing KEEP Failures on Occluded_Jct_PertIntr ===", flush=True)
    jobs = [(pol, sd, bundle_p) for pol in ("L4_DFL_Policy", "CARL_Proactive_L3_Ranker", "CARL_Proactive_L4_DFL") for sd in (6005, 6006, 6007)]
    all_events: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=9) as pool:
        for f in as_completed([pool.submit(_attribution_worker, j) for j in jobs]):
            all_events.extend(f.result())

    cause_counts: dict[str, int] = {}
    subopt = [e for e in all_events if e["cause"] != "justified_or_near_tie_keep"]
    for e in all_events:
        cause_counts[e["cause"]] = cause_counts.get(e["cause"], 0) + 1

    by_pol: dict[str, Any] = {}
    for pol in ("L4_DFL_Policy", "CARL_Proactive_L3_Ranker", "CARL_Proactive_L4_DFL"):
        sub = [e for e in all_events if e["policy"] == pol]
        bad = [e for e in sub if e["cause"] != "justified_or_near_tie_keep"]
        by_pol[pol] = {
            "audited_keep_events": len(sub),
            "suboptimal_keep_events": len(bad),
            "mean_keep_regret": round(float(np.mean([e["regret_keep"] for e in bad])) if bad else 0.0, 2),
            "mean_consec_keep": round(float(np.mean([e["consec_keep"] for e in bad])) if bad else 0.0, 2),
            "causes": {c: sum(1 for e in sub if e["cause"] == c) for c in sorted(cause_counts)},
        }

    payload = {
        "wall_s": round(time.perf_counter() - t0, 2),
        "evidence_manifest_files": len(manifest["sealed_s1_s3_files"]),
        "total_audited_keep_events": len(all_events),
        "total_suboptimal_keep_events": len(subopt),
        "cause_breakdown": cause_counts,
        "by_policy": by_pol,
    }
    (CARL_OUT_DIR / "keep_failure_attribution.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 1: `KEEP` Failure Attribution (`Occluded_Jct_PertIntr`, Seeds `6005–6007`)",
        "",
        f"> 已冻结 S1–S3 共 `{len(manifest['sealed_s1_s3_files'])}` 份核心证据哈希 -> `s1_s3_evidence_manifest.json` · 抽样审计 KEEP 决策 `{len(all_events)}` 次（其中高遗憾误选 `{len(subopt)}` 次） · 耗时 `{payload['wall_s']:.1f} s`",
        "",
        "## 一、五维互不重叠失效归因分布",
        "| 失效类别 | 次数 | 占全审计比 | 占误选 KEEP 比 |",
        "|---|---:|---:|---:|",
    ]
    for c, cnt in sorted(cause_counts.items(), key=lambda x: -x[1]):
        pct_all = 100.0 * cnt / max(1, len(all_events))
        pct_bad = (100.0 * cnt / max(1, len(subopt))) if c != "justified_or_near_tie_keep" else 0.0
        md.append(f"| `{c}` | {cnt} | {pct_all:.1f}% | {pct_bad:.1f}% |")
    md.extend([
        "",
        "## 二、分策略对照（连续 KEEP 粘性与反事实遗憾）",
        "| 策略 | 审计 KEEP 数 | 误选数 | 误选均值遗憾 | 误选前平均连续 KEEP |",
        "|---|---:|---:|---:|---:|",
    ])
    for pol, v in by_pol.items():
        md.append(f"| `{pol}` | {v['audited_keep_events']} | {v['suboptimal_keep_events']} | {v['mean_keep_regret']:.2f} | {v['mean_consec_keep']:.2f} |")
    (CARL_OUT_DIR / "keep_failure_attribution.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 1 KEEP attribution -> {CARL_OUT_DIR / 'keep_failure_attribution.md'}", flush=True)


if __name__ == "__main__":
    main()
