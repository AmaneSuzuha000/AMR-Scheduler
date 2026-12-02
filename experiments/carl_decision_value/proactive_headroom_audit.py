"""Task 1B: Proactive Recovery Window & Timing Audit (IDEA B + IDEA D, Zero New RL).

Addresses Research Brain Section Nine (`Proactive H1-H5`):
  - Ex-post aligns confirmed physical stalls at `t_block` ONLY to inspect saved causal snapshots
    at `T-10s`, `T-5s`, and `T_stall` (`H1`, `H2`, `H4`). Never leaks `t_block` to online policies!
  - Tests early causal predictability (`AUROC` of `F0` vs `F1+F2` before `t_block`, `H3`).
  - Compares closed-loop Reactive Baseline vs Causal Proactive Rule vs Causal Proactive Lookahead
    vs non-causal Hindsight-Aligned Reference (`H5`).
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import json
import pathlib
import sys
import time
from typing import Any

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.carl_decision_value import CARL_OUT_DIR, assert_carl_non_blind
from experiments.carl_decision_value.causal_features import extract_causal_feature_dict, vectorize_features
from experiments.carl_decision_value.causal_integrity import (
    _pct,
    build_carl_scenario,
    detect_causal_blocked_targets,
    fork_causal_stochastic_snapshot,
    rollout_action_outcome,
)
from experiments.cpsa_physical_migration.p3_1_recovery_executor import (
    P3_1Config,
    P3_1_PhysicalRecoverySim,
)
from experiments.cpsa_scientific_attribution.foundation_manifest import DEV_SEEDS
from experiments.cpsa_scientific_attribution.recovery_headroom_audit import (
    ACTIONS,
    apply_legal_recovery_action,
    clone_p31_snapshot,
)
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO


def _pre_stall_probe_worker(args: tuple[str, int]) -> dict[str, Any]:
    """Capture periodic causal checkpoints and ex-post `T-10s / T-5s / T_stall` counterfactuals."""
    sc, sd = args
    mp, nr, nt, hz, ekw = build_carl_scenario(sc)
    sim = P3_1_PhysicalRecoverySim(
        mp, P3_1Config(use_bay_spur_lock=True, rq_force_cap1=False, dw_force_cap1=True, enable_l2_local_repair=False, enable_l3_coop_recovery=False),
        n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw,
    )
    ctrl = sim.build_controller()
    sim.reset()
    stall_req = int(round(sim.rec_cfg.stall_trigger_s / DT_MICRO))

    # Periodic checkpoints every 2.0 s (`8` micro-steps): stores `(t_s, sim_clone, feat_rows)`
    checkpoints: list[tuple[float, P3_1_PhysicalRecoverySim]] = []
    h3_samples: list[dict[str, Any]] = []
    stall_events: list[tuple[float, str, P3_1_PhysicalRecoverySim, str, list[str], bool]] = []
    seen_stalls: set[tuple[str, int]] = set()

    for mk in range(int(round(hz / DT_MICRO))):
        if sim.micro_step % 8 == 0:
            cl_ck = fork_causal_stochastic_snapshot(sim, branch_seed=(sd * 313 + mk) & 0x7FFFFFFF)
            # Keep deterministic snapshot timing exact while saving causal risk features per active robot
            checkpoints.append((round(sim.t_s, 2), clone_p31_snapshot(sim)))
            if len(checkpoints) > 12:
                checkpoints.pop(0)
            for rid in sim.robot_ids:
                rb = sim.robots[rid]
                if rb.phase != "idle" and rb.cur_task is not None and rb.service_rem_s <= 0.0:
                    nxt = rb.route_nodes[rb.route_idx + 1] if (rb.route_nodes and rb.route_idx + 1 < len(rb.route_nodes)) else rb.cur_node
                    _, peers, intr_near = detect_causal_blocked_targets(sim, rid)
                    fdict = extract_causal_feature_dict(sim, rid, nxt, peers, intr_near)
                    h3_samples.append({
                        "t_s": round(sim.t_s, 2), "rid": rid,
                        "f0": vectorize_features(fdict, "F0"),
                        "f2": vectorize_features(fdict, "F2"),
                        "f3": vectorize_features(fdict, "F3"),
                        "future_stall": 0,
                    })

        if sim.step(ctrl, controller_name="ProactiveProbe"):
            break

        for rid in sim.robot_ids:
            if len(stall_events) >= 4:
                break
            rb = sim.robots[rid]
            if rb.phase != "idle" and rb.cur_task is not None and rb.service_rem_s <= 0.0:
                if sim._stall_ticks.get(rid, 0) == stall_req:
                    key = (rid, int(sim.t_s // 15))
                    if key not in seen_stalls:
                        seen_stalls.add(key)
                        blk_nd, peers, intr_near = detect_causal_blocked_targets(sim, rid)
                        if blk_nd is not None and (intr_near or peers):
                            stall_events.append((round(sim.t_s, 2), rid, clone_p31_snapshot(sim), blk_nd, peers, intr_near))
                            # Mark H3 ex-post label (`stall within next 10s`) on prior causal samples cleanly
                            for hs in h3_samples:
                                if hs["rid"] == rid and (sim.t_s - 10.5) <= hs["t_s"] <= (sim.t_s - 1.5):
                                    hs["future_stall"] = 1

    # Inspect up to 3 confirmed stall trajectories across aligned windows (`T-10s`, `T-5s`, `T_stall`)
    # Re-run cleanly saving checkpoints ONLY for matched stalls if needed; check from checkpoints still present?
    # Note: capture early windows dynamically from a clean matching map pass holding rolling 10s window of clones:
    aligned_rows: list[dict[str, Any]] = []
    if stall_events:
        # Second fast pass recording ONLY the exact `T-10s`, `T-5s`, `T_stall` clones for those confirmed `stall_events`
        targets = {int(round(ts * 4)): (ts, rid, blk, pr, intr) for ts, rid, _, blk, pr, intr in stall_events[:3]}
        offset_ticks: dict[int, list[tuple[str, int, str]]] = {}
        for tk_stall, (_, rid, _, _, _) in targets.items():
            for lbl, delta in (("T_minus_10s", -40), ("T_minus_5s", -20), ("T_stall", 0)):
                tk_q = max(8, tk_stall + delta)
                offset_ticks.setdefault(tk_q, []).append((lbl, tk_stall, rid))

        sim2 = P3_1_PhysicalRecoverySim(
            mp, P3_1Config(use_bay_spur_lock=True, rq_force_cap1=False, dw_force_cap1=True, enable_l2_local_repair=False, enable_l3_coop_recovery=False),
            n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw,
        )
        ctrl2 = sim2.build_controller()
        sim2.reset()
        has_stoch = (sim2.disturb_slow_prob > 1e-6 or sim2.obs_noise_pos_m > 1e-6 or bool(sim2.intruders))
        n_mc = 2 if has_stoch else 1
        max_q = max(offset_ticks)
        for mk in range(max_q + 1):
            if mk in offset_ticks:
                for lbl, tk_st, rid in offset_ticks[mk]:
                    rb = sim2.robots[rid]
                    if rb.phase == "idle" or rb.cur_task is None or not rb.route_nodes:
                        continue
                    nxt = rb.route_nodes[rb.route_idx + 1] if (rb.route_idx + 1 < len(rb.route_nodes)) else rb.cur_node
                    _, peers, intr_near = detect_causal_blocked_targets(sim2, rid)
                    fdict = extract_causal_feature_dict(sim2, rid, nxt, peers, intr_near)
                    committed = (fdict["ego_in_bay_spur"] > 0.5) or (fdict["d_blk_m"] < 1.8 and fdict["blk_cap1_throat"] > 0.5)
                    br_sd = (sd * 1000003 + mk * 97 + hash(rid)) & 0x7FFFFFFF
                    act_costs = {}
                    for act in ACTIONS:
                        out = rollout_action_outcome(
                            sim2, rid, act, nxt, peers, rollout_s=40.0, causal_mode=True, n_mc=n_mc, branch_base_seed=br_sd,
                        )
                        if out.safe and out.score > -1e8:
                            act_costs[act] = round(out.cost, 3)
                    best_act = min(act_costs, key=lambda k: act_costs[k]) if act_costs else "KEEP"
                    keep_cost = act_costs.get("KEEP", 0.0)
                    best_cost = act_costs.get(best_act, keep_cost)
                    aligned_rows.append({
                        "scenario": sc, "seed": sd, "stall_event_tick": tk_st, "window": lbl, "rid": rid,
                        "committed_window": bool(committed),
                        "best_action": best_act,
                        "advantage_vs_keep": round(keep_cost - best_cost, 3),
                        "best_cost": round(best_cost, 3),
                        "reroute_legal": "REROUTE" in act_costs,
                    })
            if sim2.step(ctrl2, controller_name="AlignReplay"):
                break

    return {
        "h3_samples": h3_samples,
        "aligned_rows": aligned_rows,
        "hindsight_stall_triggers": [(int(round(ts * 4)), rid) for ts, rid, *_ in stall_events],
    }


class ProactiveAuditSim(P3_1_PhysicalRecoverySim):
    """Closed-loop H5 test comparing Reactive vs Causal Proactive vs Hindsight Reference."""

    def __init__(self, mmap, mode: str, *, hindsight_targets: dict[int, set[str]] | None = None, **sim_kw: Any) -> None:
        self.mode = mode
        self.hindsight_targets = hindsight_targets or {}
        self.proactive_triggers: int = 0
        self.reactive_triggers: int = 0
        rec_cfg = P3_1Config(
            use_bay_spur_lock=True, rq_force_cap1=False, dw_force_cap1=True,
            enable_l2_local_repair=False, enable_l3_coop_recovery=False,
        )
        super().__init__(mmap, rec_cfg, **sim_kw)

    def reset(self) -> None:
        self.proactive_triggers = 0
        self.reactive_triggers = 0
        super().reset()

    def _macro_coordinate(self) -> None:
        t_tick = self.macro_tick
        for rid in self.robot_ids:
            rb = self.robots[rid]
            if rb.phase != "idle" and rb.cur_task is not None and rb.service_rem_s <= 0.0 and rb.route_nodes:
                true_goal = rb.cur_task.pickup if rb.phase == "to_pickup" else rb.cur_task.dropoff
                if rb.route_nodes[-1] != true_goal and rb.route_idx + 1 >= len(rb.route_nodes):
                    self._plan_robot(rid, true_goal, t_tick)

        stall_req = int(round(self.rec_cfg.stall_trigger_s / DT_MICRO))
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

            # Check whether a proactive pre-stall intervention fires strictly CAUSALLY vs hindsight
            proactive_fire = False
            if not stalled_now and self.mode in ("Causal_Proactive_Rule", "Causal_Proactive_Lookahead"):
                # Strictly CAUSAL trigger: behind ETA + upcoming reservation cone / visible intrusion BEFORE hard stall
                if (
                    feats["ego_in_bay_spur"] < 0.5
                    and feats["ego_eta_slack_s"] >= 1.5
                    and (feats["cone_conflicts_15s"] >= 2.0 or feats["vis_intr_min_dist"] < 4.5)
                    and feats["detour_alt_deg"] >= 1.0
                ):
                    proactive_fire = True
            elif not stalled_now and self.mode == "Hindsight_Aligned_Proactive":
                for qtk in range(max(0, self.micro_step - 2), self.micro_step + 3):
                    if rid in self.hindsight_targets.get(qtk, ()):
                        proactive_fire = True
                        break

            if stalled_now and blk_nd is not None and (intr_near or peers):
                self.reactive_triggers += 1
                if self.mode == "Causal_Proactive_Lookahead":
                    has_stoch = (self.disturb_slow_prob > 1e-6 or self.obs_noise_pos_m > 1e-6 or bool(self.intruders))
                    br_sd = (self.seed * 1000003 + self.micro_step * 97) & 0x7FFFFFFF
                    best_a, best_sc = "KEEP", -1e18
                    for act in ACTIONS:
                        out = rollout_action_outcome(self, rid, act, blk_nd, peers, rollout_s=40.0, causal_mode=True, n_mc=(2 if has_stoch else 1), branch_base_seed=br_sd)
                        if out.safe and out.score > best_sc:
                            best_sc, best_a = out.score, act
                    apply_legal_recovery_action(self, rid, best_a, blk_nd, peers, t_tick)
                    self._last_recovery_t_s[rid] = self.t_s
                else:
                    if not apply_legal_recovery_action(self, rid, "REROUTE", blk_nd, peers, t_tick):
                        self._last_recovery_t_s[rid] = self.t_s
            elif proactive_fire and blk_nd is not None:
                self.proactive_triggers += 1
                if self.mode == "Causal_Proactive_Lookahead":
                    has_stoch = (self.disturb_slow_prob > 1e-6 or self.obs_noise_pos_m > 1e-6 or bool(self.intruders))
                    br_sd = (self.seed * 1000003 + self.micro_step * 97 + 17) & 0x7FFFFFFF
                    best_a, best_sc = "KEEP", -1e18
                    for act in ("KEEP", "SHIFT", "REROUTE"):
                        out = rollout_action_outcome(self, rid, act, blk_nd, peers, rollout_s=40.0, causal_mode=True, n_mc=(2 if has_stoch else 1), branch_base_seed=br_sd)
                        if out.safe and out.score > best_sc:
                            best_sc, best_a = out.score, act
                    apply_legal_recovery_action(self, rid, best_a, blk_nd, peers, t_tick)
                    self._last_recovery_t_s[rid] = self.t_s
                else:
                    if not apply_legal_recovery_action(self, rid, "REROUTE", blk_nd, peers, t_tick):
                        apply_legal_recovery_action(self, rid, "SHIFT", blk_nd, peers, t_tick)
                    self._last_recovery_t_s[rid] = self.t_s

        super(P3_1_PhysicalRecoverySim, self)._macro_coordinate()


def _h5_worker(args: tuple[str, str, int, dict[int, set[str]]]) -> dict[str, Any]:
    sc, md, sd, hs_tgt = args
    mp, nr, nt, hz, ekw = build_carl_scenario(sc)
    sim = ProactiveAuditSim(mp, md, hindsight_targets=hs_tgt, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    res = sim.run_episode(sim.build_controller(), controller_name=md)
    return {
        "scenario": sc, "mode": md, "seed": sd,
        "completed": int(res.completed_tasks), "total_tasks": int(res.n_tasks),
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "wait_ratio": round(float(res.wait_ratio), 4),
        "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
        "zero_col": bool(res.zero_collisions),
        "proactive_triggers": sim.proactive_triggers,
        "reactive_triggers": sim.reactive_triggers,
    }


def main() -> None:
    CARL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()
    seeds = [assert_carl_non_blind(s) for s in DEV_SEEDS]
    scenarios = ("Map_A_Perturbed", "Occluded_Jct_Intr", "MovingAI_Room_24x24")

    print("=== [CARL Task 1B] Proactive Timing & Recovery Window Audit (`H1-H5`, Zero NN Training) ===", flush=True)
    probe_jobs = [(sc, sd) for sc in scenarios for sd in seeds]
    with ProcessPoolExecutor(max_workers=8) as pool:
        probe_outs = list(pool.map(_pre_stall_probe_worker, probe_jobs))

    all_h3 = [row for po in probe_outs for row in po["h3_samples"]]
    aligned_rows = [row for po in probe_outs for row in po["aligned_rows"]]

    # H3: Early Stall Prediction AUROC (`F0` local only vs `F2` +reservation/cone)
    y_h3 = np.asarray([r["future_stall"] for r in all_h3], dtype=int)
    auroc_f0, auroc_f2, auroc_f3 = 0.5, 0.5, 0.5
    if len(set(y_h3.tolist())) == 2 and len(y_h3) >= 30:
        half = len(all_h3) // 2
        y_tr, y_te = y_h3[:half], y_h3[half:]
        if len(set(y_tr.tolist())) == 2 and len(set(y_te.tolist())) == 2:
            for key, var_name in (("f0", "f0"), ("f2", "f2"), ("f3", "f3")):
                X_tr = np.asarray([r[key] for r in all_h3[:half]], dtype=float)
                X_te = np.asarray([r[key] for r in all_h3[half:]], dtype=float)
                mu = np.mean(X_tr, axis=0)
                sd_v = np.maximum(1e-6, np.std(X_tr, axis=0))
                clf = LogisticRegression(C=0.5, max_iter=300).fit((X_tr - mu) / sd_v, y_tr)
                auc = float(roc_auc_score(y_te, clf.predict_proba((X_te - mu) / sd_v)[:, 1]))
                if var_name == "f0":
                    auroc_f0 = auc
                elif var_name == "f2":
                    auroc_f2 = auc
                else:
                    auroc_f3 = auc

    # H1, H2, H4 window statistics
    by_win: dict[str, list[dict[str, Any]]] = {"T_minus_10s": [], "T_minus_5s": [], "T_stall": []}
    for r in aligned_rows:
        by_win[r["window"]].append(r)

    win_stats = {
        w: {
            "n": len(rs),
            "mean_best_cost": round(sum(r["best_cost"] for r in rs) / max(1, len(rs)), 2),
            "mean_adv_vs_keep": round(sum(r["advantage_vs_keep"] for r in rs) / max(1, len(rs)), 2),
            "reroute_share": round(sum(1 for r in rs if r["best_action"] == "REROUTE") / max(1, len(rs)), 3),
            "shift_share": round(sum(1 for r in rs if r["best_action"] == "SHIFT") / max(1, len(rs)), 3),
        }
        for w, rs in by_win.items()
    }
    open_rows = [r for r in aligned_rows if not r["committed_window"]]
    comm_rows = [r for r in aligned_rows if r["committed_window"]]
    commit_split = {
        "uncommitted_open_n": len(open_rows),
        "uncommitted_adv_vs_keep": round(sum(r["advantage_vs_keep"] for r in open_rows) / max(1, len(open_rows)), 2),
        "uncommitted_reroute_legal_frac": round(sum(1 for r in open_rows if r["reroute_legal"]) / max(1, len(open_rows)), 3),
        "committed_throat_n": len(comm_rows),
        "committed_adv_vs_keep": round(sum(r["advantage_vs_keep"] for r in comm_rows) / max(1, len(comm_rows)), 2),
        "committed_reroute_legal_frac": round(sum(1 for r in comm_rows if r["reroute_legal"]) / max(1, len(comm_rows)), 3),
    }

    # H5: Closed-Loop Causal Proactive vs Reactive vs Hindsight Reference
    hindsight_lookup: dict[tuple[str, int], dict[int, set[str]]] = {}
    for (sc, sd), po in zip(probe_jobs, probe_outs):
        dmap: dict[int, set[str]] = {}
        for ts_tick, rid in po["hindsight_stall_triggers"]:
            dmap.setdefault(max(4, ts_tick - 20), set()).add(rid)  # exactly 5s pre-stall ex-post oracle
        hindsight_lookup[(sc, sd)] = dmap

    h5_modes = ("Reactive_Always_REROUTE", "Causal_Proactive_Rule", "Causal_Proactive_Lookahead", "Hindsight_Aligned_Proactive")
    h5_jobs = [(sc, md, sd, (hindsight_lookup[(sc, sd)] if md == "Hindsight_Aligned_Proactive" else {})) for sc in scenarios for md in h5_modes for sd in seeds]
    with ProcessPoolExecutor(max_workers=8) as pool:
        h5_rows = list(pool.map(_h5_worker, h5_jobs))

    h5_summary: dict[str, Any] = {}
    for md in h5_modes:
        sub = [r for r in h5_rows if r["mode"] == md]
        h5_summary[md] = {
            "comp_rate_mean": round(sum(r["comp_rate"] for r in sub) / len(sub), 4),
            "wait_mean": round(sum(r["wait_ratio"] for r in sub) / len(sub), 4),
            "stalled_s_mean": round(sum(r["stalled_s"] for r in sub) / len(sub), 1),
            "proactive_triggers_avg": round(sum(r["proactive_triggers"] for r in sub) / len(sub), 1),
            "all_zero_col": all(r["zero_col"] for r in sub),
        }
        print(
            f"  [H5 {md:28s}] Comp={100*h5_summary[md]['comp_rate_mean']:5.2f}% Wait={h5_summary[md]['wait_mean']:.4f} "
            f"Stall={h5_summary[md]['stalled_s_mean']:5.1f}s ProAct={h5_summary[md]['proactive_triggers_avg']:4.1f} Safe={h5_summary[md]['all_zero_col']}",
            flush=True,
        )

    payload = {
        "wall_s": round(time.perf_counter() - t_all, 2),
        "n_aligned_window_samples": len(aligned_rows),
        "h1_h4_window_comparison": win_stats,
        "h2_commitment_window_split": commit_split,
        "h3_early_stall_auroc": {
            "f0_local": round(auroc_f0, 4),
            "f2_plus_res_cone": round(auroc_f2, 4),
            "f3_plus_commit": round(auroc_f3, 4),
            "n_samples": len(all_h3),
        },
        "h5_closed_loop_summary": h5_summary,
        "h5_rows": h5_rows,
    }
    (CARL_OUT_DIR / "proactive_recovery_headroom_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 1B: Proactive Recovery Timing & Commitment Window Audit (`H1-H5`)",
        "",
        f"> 总耗时: `{payload['wall_s']:.2f} s` · 对齐阻塞窗口样本: `{len(aligned_rows)}`（仅作事后时间戳对齐，线上严格零泄漏）",
        "",
        "## 一、H1/H4 干预时机对比 (`T-10s` vs `T-5s` vs `T_stall`) 与 H2 承诺窗口边界",
        "| 窗口位置 | 样本数 | 最优反事实代价 (`C_40`) | 相对 `KEEP` 净收益 | `REROUTE` 占比 | `SHIFT` 占比 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for w in ("T_minus_10s", "T_minus_5s", "T_stall"):
        ws = win_stats[w]
        md.append(f"| `{w}` | {ws['n']} | {ws['mean_best_cost']:.2f} | {ws['mean_adv_vs_keep']:.2f} | {100*ws['reroute_share']:.1f}% | {100*ws['shift_share']:.1f}% |")
    md.extend([
        "",
        f"- **H2 承诺边界差异**：开放未承诺区 (`n={commit_split['uncommitted_open_n']}`) vs 已入喉道承诺区 (`n={commit_split['committed_throat_n']}`) 相对 `KEEP` 净收益 = **`{commit_split['uncommitted_adv_vs_keep']:.2f}` vs `{commit_split['committed_adv_vs_keep']:.2f}`**（`REROUTE` 合法率 `{100*commit_split['uncommitted_reroute_legal_frac']:.1f}%` vs `{100*commit_split['committed_reroute_legal_frac']:.1f}%`）。",
        f"- **H3 提前 2–10s 阻塞可预测性 (AUROC)**：`F0_local = {auroc_f0:.4f}` -> `F2_res_cone = {auroc_f2:.4f}` -> `F3_commit = {auroc_f3:.4f}` (`n={len(all_h3)}`)。",
        "",
        "## 二、H5 闭环在线因果主动策略 vs 事后先知对齐参考 vs 被动恢复",
        "| 模式 | 均完工率 | WaitRatio | StallS (s) | 主动触发次 | ZeroCol |",
        "|---|---:|---:|---:|---:|:---:|",
    ])
    for md_n in h5_modes:
        s = h5_summary[md_n]
        md.append(f"| `{md_n}` | **{100*s['comp_rate_mean']:.2f}%** | {s['wait_mean']:.4f} | {s['stalled_s_mean']:.1f} | {s['proactive_triggers_avg']:.1f} | `{s['all_zero_col']}` |")
    (CARL_OUT_DIR / "proactive_recovery_headroom_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 1B proactive headroom report -> {CARL_OUT_DIR / 'proactive_recovery_headroom_report.md'}", flush=True)


if __name__ == "__main__":
    main()
