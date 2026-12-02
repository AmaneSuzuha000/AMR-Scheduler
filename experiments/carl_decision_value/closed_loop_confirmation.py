"""Task 6: Held-Out Closed-Loop Confirmation (`CARL L0-L4` vs Re-Determined Strongest Det).

Evaluates frozen Train-fitted models on strictly cluster-isolated Held-Out Dev scenarios
(unseen seeds 6005-6007, unseen high perturbations, unseen MovingAI_Room & Map_B),
with ZERO touch on blind seeds 8001-8010. Dynamically re-determines strongest det baseline
and tests all 6 Research Brain pass criteria (>= +3% rel gain, zero collisions, P95 <= 15 ms).
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import math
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
from experiments.carl_decision_value.causal_features import extract_causal_feature_dict, vectorize_features
from experiments.carl_decision_value.causal_integrity import (
    _pct,
    _paired_stats,
    build_carl_scenario,
    detect_causal_blocked_targets,
    rollout_action_outcome,
)
from experiments.carl_decision_value.strong_recovery_baselines import choose_deterministic_action
from experiments.cpsa_physical_migration.p3_1_recovery_executor import (
    P3_1Config,
    P3_1_PhysicalRecoverySim,
)
from experiments.cpsa_scientific_attribution.recovery_headroom_audit import (
    ACTIONS,
    apply_legal_recovery_action,
)
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO


class LearnedClosedLoopSim(P3_1_PhysicalRecoverySim):
    """Runs trained CARL L0-L4 model or deterministic / lookahead comparator causally in closed loop."""

    def __init__(self, mmap, policy_name: str, bundle: dict[str, Any] | None = None, **sim_kw: Any) -> None:
        self.policy_name = policy_name
        self.bundle = bundle
        self.decision_latencies_ms: list[float] = []
        self.inference_latencies_ms: list[float] = []
        self.decision_count: int = 0
        self.action_counts: dict[str, int] = {a: 0 for a in ACTIONS}
        self._last_nonprogress_pose: dict[str, tuple[str, float, float]] = {}
        self._mlp_layers = None
        if bundle and policy_name in ("L3_CostSensitiveRanker", "L4_DFL_Policy", "CARL_Proactive_L3_Ranker", "CARL_Proactive_L4_DFL"):
            key_m = (
                "L3_CostSensitiveRanker" if policy_name == "CARL_Proactive_L3_Ranker"
                else ("L4_DFL_Policy" if policy_name == "CARL_Proactive_L4_DFL" else policy_name)
            )
            self._mlp_layers = bundle[key_m]
        rec_cfg = P3_1Config(
            use_bay_spur_lock=True, rq_force_cap1=False, dw_force_cap1=True,
            enable_l2_local_repair=False, enable_l3_coop_recovery=False,
        )
        super().__init__(mmap, rec_cfg, **sim_kw)

    def reset(self) -> None:
        self.decision_latencies_ms = []
        self.inference_latencies_ms = []
        self.decision_count = 0
        self.action_counts = {a: 0 for a in ACTIONS}
        self._last_nonprogress_pose = {}
        super().reset()

    def _score_actions(self, feats: dict[str, float]) -> dict[str, float]:
        assert self.bundle is not None
        x_raw = np.asarray(vectorize_features(feats, str(self.bundle["tier"])), dtype=float)
        x = (x_raw - self.bundle["mu"]) / self.bundle["sd"]
        if self._mlp_layers is not None:
            h = x[None, :]
            for idx, (w_mat, b_vec) in enumerate(self._mlp_layers):
                h = h @ w_mat.T + b_vec
                if idx < len(self._mlp_layers) - 1:
                    h = np.maximum(0.0, h)
            logits = h[0]
            return {a: float(logits[i]) for i, a in enumerate(ACTIONS)}
        regs = self.bundle[self.policy_name]
        x2 = x[None, :]
        return {a: (-float(regs[a].predict(x2)[0]) if a in regs else -1e6) for a in ACTIONS}

    def _macro_coordinate(self) -> None:
        t_tick = self.macro_tick
        for rid in self.robot_ids:
            rb = self.robots[rid]
            if rb.phase != "idle" and rb.cur_task is not None and rb.service_rem_s <= 0.0 and rb.route_nodes:
                true_goal = rb.cur_task.pickup if rb.phase == "to_pickup" else rb.cur_task.dropoff
                if rb.route_nodes[-1] != true_goal and rb.route_idx + 1 >= len(rb.route_nodes):
                    self._plan_robot(rid, true_goal, t_tick)

        stall_req = int(round(self.rec_cfg.stall_trigger_s / DT_MICRO))
        is_proactive_mode = self.policy_name in (
            "Causal_Proactive_P31_Det", "CARL_Proactive_L3_Ranker", "CARL_Proactive_L4_DFL", "Causal_Proactive_Lookahead"
        )
        for rid in self.robot_ids:
            rb = self.robots[rid]
            if rb.phase == "idle" or rb.cur_task is None or rb.service_rem_s > 0.0 or not rb.route_nodes:
                continue
            if (self.t_s - self._last_recovery_t_s.get(rid, -999.0)) < self.rec_cfg.recovery_cooldown_s:
                continue

            stalled_now = self._stall_ticks.get(rid, 0) >= stall_req
            blk_nd, peers, intr_near = detect_causal_blocked_targets(self, rid)
            nxt_nd = blk_nd or (rb.route_nodes[rb.route_idx + 1] if rb.route_idx + 1 < len(rb.route_nodes) else rb.cur_node)
            feats = extract_causal_feature_dict(self, rid, nxt_nd, peers, intr_near)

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

            t0 = time.perf_counter()
            self.decision_count += 1

            # Causal same-pose non-progress hysteresis: forbid repeating passive WAIT/SHIFT/REORDER without moving >= 0.45 m
            prev_act, px, py = self._last_nonprogress_pose.get(rid, ("", -999.0, -999.0))
            stuck_same_pose = math.hypot(rb.x - px, rb.y - py) < 0.45 and prev_act in ("KEEP", "SHIFT", "REORDER")
            passive_set = {"KEEP", "SHIFT", "REORDER"}

            if self.policy_name in ("Causal_Lookahead_M3", "Causal_Proactive_Lookahead"):
                has_stoch = (self.disturb_slow_prob > 1e-6 or self.obs_noise_pos_m > 1e-6 or bool(self.intruders))
                br_sd = (self.seed * 1000003 + self.micro_step * 131 + self.decision_count * 31) & 0x7FFFFFFF
                raw_cands = ACTIONS if reactive_fire else ("KEEP", "SHIFT", "REROUTE")
                cands = tuple(a for a in raw_cands if not (stuck_same_pose and a in passive_set)) or ("REROUTE", "COOPERATE")
                best_a, best_sc = cands[-1], -1e18
                for act in cands:
                    out = rollout_action_outcome(
                        self, rid, act, blk_nd, peers,
                        rollout_s=40.0, causal_mode=True, n_mc=(2 if (has_stoch and not reactive_fire) else (3 if has_stoch else 1)),
                        branch_base_seed=br_sd,
                    )
                    if out.safe and out.score > best_sc:
                        best_sc, best_a = out.score, act
                self.inference_latencies_ms.append((time.perf_counter() - t0) * 1000.0)
                apply_legal_recovery_action(self, rid, best_a, blk_nd, peers, t_tick)
                self._last_recovery_t_s[rid] = self.t_s
                self._last_nonprogress_pose[rid] = (best_a, rb.x, rb.y)
                self.action_counts[best_a] += 1
            elif self.bundle is not None and (self.policy_name in self.bundle or self.policy_name in ("CARL_Proactive_L3_Ranker", "CARL_Proactive_L4_DFL")):
                scores = self._score_actions(feats)
                self.inference_latencies_ms.append((time.perf_counter() - t0) * 1000.0)
                raw_allowed = ACTIONS if reactive_fire else ("KEEP", "SHIFT", "REROUTE")
                allowed = tuple(a for a in raw_allowed if not (stuck_same_pose and a in passive_set)) or ("REROUTE", "COOPERATE")
                order = sorted(allowed, key=lambda a: scores[a], reverse=True)
                chosen = "KEEP"
                for cand in order:
                    if apply_legal_recovery_action(self, rid, cand, blk_nd, peers, t_tick):
                        chosen = cand
                        break
                self._last_recovery_t_s[rid] = self.t_s
                self._last_nonprogress_pose[rid] = (chosen, rb.x, rb.y)
                self.action_counts[chosen] += 1
            elif self.policy_name == "Causal_Proactive_P31_Det":
                self.inference_latencies_ms.append((time.perf_counter() - t0) * 1000.0)
                if proactive_fire and not stuck_same_pose:
                    if not apply_legal_recovery_action(self, rid, "REROUTE", blk_nd, peers, t_tick):
                        apply_legal_recovery_action(self, rid, "SHIFT", blk_nd, peers, t_tick)
                        self._last_nonprogress_pose[rid] = ("SHIFT", rb.x, rb.y)
                    else:
                        self._last_nonprogress_pose[rid] = ("REROUTE", rb.x, rb.y)
                    self._last_recovery_t_s[rid] = self.t_s
                else:
                    if not apply_legal_recovery_action(self, rid, "REROUTE", blk_nd, peers, t_tick):
                        if not apply_legal_recovery_action(self, rid, "COOPERATE", blk_nd, peers, t_tick):
                            self._last_recovery_t_s[rid] = self.t_s
                        self._last_nonprogress_pose[rid] = ("COOPERATE", rb.x, rb.y)
                    else:
                        self._last_nonprogress_pose[rid] = ("REROUTE", rb.x, rb.y)
            else:
                self.inference_latencies_ms.append((time.perf_counter() - t0) * 1000.0)
                if stuck_same_pose and self.policy_name in ("Strong_Det_Hierarchy", "Progress_Stall_Selector", "Queue_Cone_Prop_Rule"):
                    if apply_legal_recovery_action(self, rid, "REROUTE", blk_nd, peers, t_tick) or apply_legal_recovery_action(self, rid, "COOPERATE", blk_nd, peers, t_tick):
                        self._last_nonprogress_pose[rid] = ("REROUTE", rb.x, rb.y)
                        self.action_counts["REROUTE"] += 1
                    else:
                        self._last_recovery_t_s[rid] = self.t_s
                        self._last_nonprogress_pose[rid] = ("KEEP", rb.x, rb.y)
                        self.action_counts["KEEP"] += 1
                else:
                    if not choose_deterministic_action(self.policy_name, self, rid, blk_nd, peers, intr_near, feats, t_tick):
                        self._last_recovery_t_s[rid] = self.t_s
                        self._last_nonprogress_pose[rid] = ("KEEP", rb.x, rb.y)
                        self.action_counts["KEEP"] += 1
                    else:
                        self._last_nonprogress_pose[rid] = ("ACT", rb.x, rb.y)
                        self.action_counts["REROUTE"] += 1
            self.decision_latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        super(P3_1_PhysicalRecoverySim, self)._macro_coordinate()


def _task6_worker(args: tuple[str, str, int, str | None]) -> dict[str, Any]:
    sc, pol, sd, bundle_path = args
    sd = assert_carl_non_blind(sd)
    bundle = None
    if bundle_path is not None:
        with pathlib.Path(bundle_path).open("rb") as f:
            bundle = pickle.load(f)
    mp, nr, nt, hz, ekw = build_carl_scenario(sc)
    t0 = time.perf_counter()
    sim = LearnedClosedLoopSim(mp, pol, bundle=bundle, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    res = sim.run_episode(sim.build_controller(), controller_name=pol)
    return {
        "scenario": sc, "policy": pol, "seed": sd,
        "completed": int(res.completed_tasks), "total_tasks": int(res.n_tasks),
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "wait_ratio": round(float(res.wait_ratio), 4),
        "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
        "zero_col": bool(res.zero_collisions),
        "ep_wall_s": round(time.perf_counter() - t0, 2),
        "p95_ms": _pct(sim.decision_latencies_ms, 0.95),
        "inf_p95_ms": _pct(sim.inference_latencies_ms, 0.95),
        "action_counts": sim.action_counts,
        "latencies_ms": sim.decision_latencies_ms,
        "inf_latencies_ms": sim.inference_latencies_ms,
    }


def main() -> None:
    CARL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()
    bundle_p = str(CARL_OUT_DIR / "models" / "carl_models_bundle.pkl")
    bundle_p_raw = pathlib.Path(CARL_OUT_DIR / "models" / "carl_models_bundle.pkl")
    if not bundle_p_raw.exists():
        raise FileNotFoundError(f"Missing trained model bundle {bundle_p_raw}; run Task 5 first.")

    # Convert PyTorch state_dict layers to pure NumPy arrays in parent process so 0 workers load torch DLLs
    import torch  # noqa: F401 (only needed in parent once)
    with bundle_p_raw.open("rb") as f:
        raw_b = pickle.load(f)
    eval_b = dict(raw_b)
    for k in ("L3_CostSensitiveRanker", "L4_DFL_Policy"):
        sd = raw_b[k]
        eval_b[k] = [
            (sd[f"net.{j}.weight"].detach().cpu().numpy().astype(float), sd[f"net.{j}.bias"].detach().cpu().numpy().astype(float))
            for j in (0, 2, 4)
        ]
    eval_bundle_p = str(CARL_OUT_DIR / "models" / "carl_eval_numpy_bundle.pkl")
    with pathlib.Path(eval_bundle_p).open("wb") as f:
        pickle.dump(eval_b, f)

    # Strict held-out seeds [6005, 6006, 6007] + unseen maps & perturbation families (8001-8010 untouched!)
    held_seeds = [assert_carl_non_blind(s) for s in (6005, 6006, 6007)]
    held_scenarios = (
        "Map_A_Perturbed",
        "Map_A_HeavyPert",
        "Occluded_Jct_PertIntr",
        "MovingAI_Room_24x24",
        "Map_B_Perturbed",
    )
    det_pols = (
        "Always_REROUTE",
        "P3_1_Default",
        "Strong_Det_Hierarchy",
        "Progress_Stall_Selector",
        "Queue_Cone_Prop_Rule",
        "Causal_Proactive_P31_Det",
    )
    learned_pols = (
        "L0_LinearCostReg",
        "L1_TreeGBDT",
        "L2_CompactMLP",
        "L3_CostSensitiveRanker",
        "L4_DFL_Policy",
        "CARL_Proactive_L3_Ranker",
        "CARL_Proactive_L4_DFL",
    )
    lookahead_pols = ("Causal_Lookahead_M3", "Causal_Proactive_Lookahead")
    all_pols = det_pols + learned_pols + lookahead_pols

    print("=== [CARL Task 6] Held-Out Closed-Loop Confirmation (Seeds 6005-6007 + Unseen Topologies) ===", flush=True)
    jobs = [(sc, pol, sd, (eval_bundle_p if pol in learned_pols else None)) for sc in held_scenarios for pol in all_pols for sd in held_seeds]
    # Submit longest jobs first (Lookahead + MovingAI_Room_24x24) so stragglers balance cleanly across all workers!
    jobs.sort(key=lambda j: (0 if j[1] in lookahead_pols else 1, 0 if "MovingAI" in j[0] else 1))
    with ProcessPoolExecutor(max_workers=12) as pool:
        futs = [pool.submit(_task6_worker, j) for j in jobs]
        rows = [fut.result() for fut in as_completed(futs)]

    summary: dict[str, Any] = {}
    for pol in all_pols:
        sub = [r for r in rows if r["policy"] == pol]
        lats = [v for r in sub for v in r["latencies_ms"]]
        inf_lats = [v for r in sub for v in r["inf_latencies_ms"]]
        summary[pol] = {
            "comp_rate_mean": round(sum(r["comp_rate"] for r in sub) / len(sub), 4),
            "wait_mean": round(sum(r["wait_ratio"] for r in sub) / len(sub), 4),
            "stalled_s_mean": round(sum(r["stalled_s"] for r in sub) / len(sub), 1),
            "all_zero_col": all(r["zero_col"] for r in sub),
            "p50_ms": _pct(lats, 0.50),
            "p95_ms": _pct(lats, 0.95),
            "p99_ms": _pct(lats, 0.99),
            "inf_p95_ms": _pct(inf_lats, 0.95),
            "is_deterministic": pol in det_pols,
            "is_learned": pol in learned_pols,
        }
        print(
            f"  [{pol:26s}] Comp={100*summary[pol]['comp_rate_mean']:5.2f}% Wait={summary[pol]['wait_mean']:.4f} "
            f"Stall={summary[pol]['stalled_s_mean']:5.1f}s InfP95={summary[pol]['inf_p95_ms']:5.2f}ms Safe={summary[pol]['all_zero_col']}",
            flush=True,
        )

    best_det = max(det_pols, key=lambda p: summary[p]["comp_rate_mean"])
    best_det_rate = summary[best_det]["comp_rate_mean"]
    best_learned = max(learned_pols, key=lambda p: summary[p]["comp_rate_mean"])
    best_lr_rate = summary[best_learned]["comp_rate_mean"]
    best_lookahead = max(lookahead_pols, key=lambda p: summary[p]["comp_rate_mean"])
    lookahead_rate = summary[best_lookahead]["comp_rate_mean"]

    lr_rel_gain_pct = round(100.0 * (best_lr_rate - best_det_rate) / max(1e-6, best_det_rate), 2)
    look_rel_gain_pct = round(100.0 * (lookahead_rate - best_det_rate) / max(1e-6, best_det_rate), 2)

    paired_lr_vs_det = _paired_stats(
        [r["comp_rate"] for r in rows if r["policy"] == best_learned],
        [r["comp_rate"] for r in rows if r["policy"] == best_det],
    )
    paired_look_vs_det = _paired_stats(
        [r["comp_rate"] for r in rows if r["policy"] == best_lookahead],
        [r["comp_rate"] for r in rows if r["policy"] == best_det],
    )

    sc_wins = 0
    non_degrading = True
    by_sc_delta: dict[str, dict[str, float]] = {}
    for sc in held_scenarios:
        r_det = sum(r["comp_rate"] for r in rows if r["scenario"] == sc and r["policy"] == best_det) / len(held_seeds)
        r_lr = sum(r["comp_rate"] for r in rows if r["scenario"] == sc and r["policy"] == best_learned) / len(held_seeds)
        r_lk = sum(r["comp_rate"] for r in rows if r["scenario"] == sc and r["policy"] == best_lookahead) / len(held_seeds)
        by_sc_delta[sc] = {"best_det": round(r_det, 4), "best_learned": round(r_lr, 4), "causal_lookahead": round(r_lk, 4)}
        if r_lr > r_det + 1e-4:
            sc_wins += 1
        if r_lr < r_det - 0.02:
            non_degrading = False

    gates = {
        "criterion_1_rel_gain_ge_3pct": bool(lr_rel_gain_pct >= 3.0),
        "criterion_2_paired_ci_pos": bool(paired_lr_vs_det["ci95"][0] > 0.0 and paired_lr_vs_det["wilcoxon_p"] < 0.05),
        "criterion_3_zero_col_and_non_degrade": bool(summary[best_learned]["all_zero_col"] and non_degrading),
        "criterion_4_multi_map_consistent": bool(sc_wins >= 2),
        "criterion_5_realtime_p95_le_15ms": bool(summary[best_learned]["inf_p95_ms"] <= 15.0),
        "criterion_6_causal_lookahead_ge_3pct": bool(look_rel_gain_pct >= 3.0),
    }

    rows_clean = [{k: v for k, v in r.items() if k not in ("latencies_ms", "inf_latencies_ms")} for r in rows]
    payload = {
        "wall_s": round(time.perf_counter() - t_all, 2),
        "held_scenarios": list(held_scenarios),
        "held_seeds": held_seeds,
        "strongest_heldout_det": best_det,
        "strongest_heldout_det_rate": best_det_rate,
        "best_learned_model": best_learned,
        "best_learned_rate": best_lr_rate,
        "learned_rel_gain_pct": lr_rel_gain_pct,
        "best_causal_lookahead": best_lookahead,
        "causal_lookahead_rate": lookahead_rate,
        "causal_lookahead_rel_gain_pct": look_rel_gain_pct,
        "paired_learned_vs_det": paired_lr_vs_det,
        "paired_lookahead_vs_det": paired_look_vs_det,
        "by_scenario_comparison": by_sc_delta,
        "pass_criteria": gates,
        "summary_by_policy": summary,
        "rows": rows_clean,
    }
    (CARL_OUT_DIR / "heldout_closed_loop_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 6: Held-Out Closed-Loop Confirmation Report (`IF-CARL-DECISION-VALUE-01`)",
        "",
        f"> 样本外场景: `{len(held_scenarios)}` 个 · 种子: `{held_seeds}`（盲测 `8001-8010` 严格零触碰）",
        f"> 样本外最强确定性基线: **`{best_det}` ({100*best_det_rate:.2f}%)** · 最优轻量学习器: **`{best_learned}` ({100*best_lr_rate:.2f}%, 相对增益 `{lr_rel_gain_pct:+.2f}%`)** · `{best_lookahead}`: **`{100*lookahead_rate:.2f}%` (`{look_rel_gain_pct:+.2f}%`)**",
        "",
        "## 一、全策略闭环表现汇总",
        "| 策略 | 类别 | 均完工率 | WaitRatio | StallS (s) | 选择器 P95 (ms) | 总决策 P95 (ms) | ZeroCol |",
        "|---|---|---:|---:|---:|---:|---:|:---:|",
    ]
    for pol in all_pols:
        s = summary[pol]
        kind = "Deterministic" if s["is_deterministic"] else ("Learned Causal" if s["is_learned"] else "Causal Lookahead")
        md.append(
            f"| `{pol}` | {kind} | **{100*s['comp_rate_mean']:.2f}%** | {s['wait_mean']:.4f} | "
            f"{s['stalled_s_mean']:.1f} | {s['inf_p95_ms']:.2f} | {s['p95_ms']:.2f} | `{s['all_zero_col']}` |"
        )
    md.extend([
        "",
        "## 二、分场景展开与配对检验",
        f"- `{best_learned}` vs `{best_det}`: paired mean `{paired_lr_vs_det['mean_diff']:+.4f}`, 95% CI `{paired_lr_vs_det['ci95']}`, Wilcoxon `p={paired_lr_vs_det['wilcoxon_p']:.5f}`",
        f"- `{best_lookahead}` vs `{best_det}`: paired mean `{paired_look_vs_det['mean_diff']:+.4f}`, 95% CI `{paired_look_vs_det['ci95']}`, Wilcoxon `p={paired_look_vs_det['wilcoxon_p']:.5f}`",
        f"- 6 项准入条件判定: `{gates}`",
    ])
    (CARL_OUT_DIR / "heldout_closed_loop_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 6 held-out report -> {CARL_OUT_DIR / 'heldout_closed_loop_report.md'}", flush=True)


if __name__ == "__main__":
    main()
