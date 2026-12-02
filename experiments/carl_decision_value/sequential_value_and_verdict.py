"""Tasks 7 & 8: Conditional Sequential Value Audit, Novelty Matrix & Gate RL Admission Verdict.

Dynamically aggregates all Tasks 1-6 JSON reports into Deliverables 7, 8, and 9:
  7. `sequential_decision_value_report.{json,md}` (Markov coupling & 1-step DFL vs sequence gap)
  8. `carl_novelty_matrix.{json,md}` (re-audited strictly against 11 curated literature papers)
  9. `gate_rl_admission_verdict.{json,md}` (objective GO/HOLD decision on SMDP-PPO & blind holdout)
"""

from __future__ import annotations

import json
import pathlib
import sys
import time
from typing import Any

import numpy as np
from sklearn.linear_model import Ridge

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.carl_decision_value import CARL_OUT_DIR, assert_carl_non_blind
from experiments.carl_decision_value.causal_features import vectorize_features
from experiments.carl_decision_value.causal_integrity import _pct, build_carl_scenario
from experiments.carl_decision_value.feature_information_audit import event_cost_vector, load_recovery_dataset
from experiments.cpsa_scientific_attribution.foundation_manifest import (
    OUT_DIR as ATTR_OUT_DIR,
    verify_manifest_unchanged,
)
from experiments.cpsa_scientific_attribution.recovery_headroom_audit import ACTIONS


def _measure_student_e2e_chain_latency() -> dict[str, Any]:
    """Measure full online E2E student decision chain: extract + selector + legality/replan + macro tick."""
    import pickle
    import experiments.carl_decision_value.closed_loop_confirmation as cc_mod

    eval_p = CARL_OUT_DIR / "models" / "carl_eval_numpy_bundle.pkl"
    raw_p = CARL_OUT_DIR / "models" / "carl_models_bundle.pkl"
    b_path = eval_p if eval_p.exists() else raw_p
    if not b_path.exists():
        return {"measured": False, "reason": "missing_model_bundle"}
    with b_path.open("rb") as f:
        bundle = pickle.load(f)

    sd = assert_carl_non_blind(6005)
    orig_det = cc_mod.detect_causal_blocked_targets
    orig_ext = cc_mod.extract_causal_feature_dict
    orig_app = cc_mod.apply_legal_recovery_action

    res_by_pol: dict[str, Any] = {}
    try:
        for pol in ("P3_1_Default", "CARL_Proactive_L3_Ranker", "CARL_Proactive_L4_DFL"):
            det_ext_ms: list[float] = []
            sel_ms: list[float] = []
            app_ms: list[float] = []
            e2e_event_ms: list[float] = []
            macro_tick_ms: list[float] = []

            for sc in ("Occluded_Jct_PertIntr", "MovingAI_Room_24x24"):
                mp, nr, nt, hz, ekw = build_carl_scenario(sc)
                last_ext: dict[str, float] = {}

                def _w_det(sim_obj, rid, _orig=orig_det):
                    t_a = time.perf_counter()
                    out = _orig(sim_obj, rid)
                    last_ext[f"d_{rid}"] = (time.perf_counter() - t_a) * 1000.0
                    return out

                def _w_ext(sim_obj, rid, nxt_nd, peers, intr_near, _orig=orig_ext):
                    t_a = time.perf_counter()
                    out = _orig(sim_obj, rid, nxt_nd, peers, intr_near)
                    ms = last_ext.get(f"d_{rid}", 0.0) + (time.perf_counter() - t_a) * 1000.0
                    last_ext[f"e_{rid}"] = ms
                    last_ext[f"app_sum_{rid}"] = 0.0
                    last_ext["last_sel"] = 0.0
                    det_ext_ms.append(ms)
                    return out

                def _w_app(sim_obj, rid, act, blk_nd, peers, t_tick, _orig=orig_app):
                    t_a = time.perf_counter()
                    ok = _orig(sim_obj, rid, act, blk_nd, peers, t_tick)
                    am = (time.perf_counter() - t_a) * 1000.0
                    app_ms.append(am)
                    last_ext[f"app_sum_{rid}"] = last_ext.get(f"app_sum_{rid}", 0.0) + am
                    if ok:
                        e2e_event_ms.append(last_ext.get(f"e_{rid}", 0.0) + last_ext.get("last_sel", 0.0) + last_ext[f"app_sum_{rid}"])
                    return ok

                cc_mod.detect_causal_blocked_targets = _w_det
                cc_mod.extract_causal_feature_dict = _w_ext
                cc_mod.apply_legal_recovery_action = _w_app

                class _E2EProbeSim(cc_mod.LearnedClosedLoopSim):
                    def _score_actions(self, feats: dict[str, float]) -> dict[str, float]:
                        t_a = time.perf_counter()
                        sc_out = super()._score_actions(feats)
                        sm = (time.perf_counter() - t_a) * 1000.0
                        sel_ms.append(sm)
                        last_ext["last_sel"] = sm
                        return sc_out

                    def _macro_coordinate(self) -> None:
                        t_m = time.perf_counter()
                        super()._macro_coordinate()
                        macro_tick_ms.append((time.perf_counter() - t_m) * 1000.0)

                sim = _E2EProbeSim(
                    mp,
                    pol,
                    bundle=(bundle if pol != "P3_1_Default" else None),
                    n_robots=nr,
                    n_tasks=nt,
                    horizon_s=hz,
                    seed=sd,
                    robust_safety=True,
                    **ekw,
                )
                sim.run_episode(sim.build_controller(), controller_name=pol)

            res_by_pol[pol] = {
                "n_extract_calls": len(det_ext_ms),
                "n_decision_events": len(e2e_event_ms),
                "detect_extract_p50_ms": _pct(det_ext_ms, 0.50),
                "detect_extract_p95_ms": _pct(det_ext_ms, 0.95),
                "selector_p50_ms": _pct(sel_ms, 0.50),
                "selector_p95_ms": _pct(sel_ms, 0.95),
                "legality_replan_p50_ms": _pct(app_ms, 0.50),
                "legality_replan_p95_ms": _pct(app_ms, 0.95),
                "e2e_decision_event_p50_ms": _pct(e2e_event_ms, 0.50),
                "e2e_decision_event_p95_ms": _pct(e2e_event_ms, 0.95),
                "macro_tick_total_p95_ms": _pct(macro_tick_ms, 0.95),
            }
    finally:
        cc_mod.detect_causal_blocked_targets = orig_det
        cc_mod.extract_causal_feature_dict = orig_ext
        cc_mod.apply_legal_recovery_action = orig_app

    return {"measured": True, "probe_scenarios": ["Occluded_Jct_PertIntr", "MovingAI_Room_24x24"], "probe_seed": sd, "by_policy": res_by_pol}


def _load(name: str, base: pathlib.Path = CARL_OUT_DIR) -> dict[str, Any]:
    p = base / name
    if not p.exists():
        raise FileNotFoundError(f"Missing required report: {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def main() -> None:
    CARL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()

    ok_manifest, drifted = verify_manifest_unchanged()
    t1 = _load("crn_causal_integrity_report.json")
    t1b = _load("proactive_recovery_headroom_report.json") if (CARL_OUT_DIR / "proactive_recovery_headroom_report.json").exists() else {}
    t2 = _load("strong_baseline_registry.json")
    t3 = _load("recovery_dataset_manifest.json")
    t3_v2 = _load("recovery_dataset_v2_manifest.json") if (CARL_OUT_DIR / "recovery_dataset_v2_manifest.json").exists() else {}
    t4 = _load("information_value_ablation.json")
    t5 = _load("cost_sensitive_learning_report.json")
    t6 = _load("heldout_closed_loop_report.json")
    prior_lit = _load("literature_novelty_matrix.json", base=ATTR_OUT_DIR)
    events = load_recovery_dataset()

    # ------------------------------------------------------------------
    # Task 7: Conditional Sequential Coupling & 1-Step Myopic vs Multi-Step Gap
    # ------------------------------------------------------------------
    print("=== [CARL Task 7] Auditing Inter-Event Sequential Coupling ===", flush=True)
    short_long_reversals = 0
    total_paired = 0
    for e in events:
        c20 = {}
        c60 = {}
        for a in ACTIONS:
            if not e["legal_mask"].get(a, False):
                continue
            h20 = e["causal_mc"][a]["horizons"].get("h20", {})
            h60 = e["causal_mc"][a]["horizons"].get("h60", {})
            if h20.get("safe") and h60.get("safe"):
                c20[a] = float(h20["cost"])
                c60[a] = float(h60["cost"])
        if len(c20) >= 2:
            total_paired += 1
            b20 = min(c20, key=lambda k: c20[k])
            b60 = min(c60, key=lambda k: c60[k])
            if b20 != b60:
                short_long_reversals += 1

    rev_rate = short_long_reversals / max(1, total_paired)
    retrigger_events = [e for e in events if e.get("next_same_robot_event_dt_s") is not None]
    retrigger_frac = len(retrigger_events) / max(1, len(events))
    mean_retrigger_dt = (
        sum(float(e["next_same_robot_event_dt_s"]) for e in retrigger_events) / max(1, len(retrigger_events))
        if retrigger_events else 0.0
    )

    # Check if behavior action predictability of post_stall_delta improves transition forecast
    tr_seq = [e for e in events if e["split"] == "train" and e.get("post_stall_delta_s") is not None]
    te_seq = [e for e in events if e["split"] in ("val", "dev_test") and e.get("post_stall_delta_s") is not None]
    seq_r2_delta = 0.0
    if len(tr_seq) >= 20 and len(te_seq) >= 10:
        tier = str(t5.get("feature_tier", "F3"))
        X_tr0 = np.asarray([vectorize_features(e["features"], tier) for e in tr_seq], dtype=float)
        X_te0 = np.asarray([vectorize_features(e["features"], tier) for e in te_seq], dtype=float)
        act_list = sorted({str(e["behavior_chosen_action"]) for e in events})
        A_tr = np.asarray([[1.0 if str(e["behavior_chosen_action"]) == a else 0.0 for a in act_list] for e in tr_seq], dtype=float)
        A_te = np.asarray([[1.0 if str(e["behavior_chosen_action"]) == a else 0.0 for a in act_list] for e in te_seq], dtype=float)
        y_tr = np.asarray([float(e["post_stall_delta_s"]) for e in tr_seq], dtype=float)
        y_te = np.asarray([float(e["post_stall_delta_s"]) for e in te_seq], dtype=float)
        m0 = Ridge(alpha=10.0).fit(X_tr0, y_tr)
        m1 = Ridge(alpha=10.0).fit(np.hstack([X_tr0, A_tr]), y_tr)
        p0 = m0.predict(X_te0)
        p1 = m1.predict(np.hstack([X_te0, A_te]))
        den = max(1e-6, float(np.sum((y_te - np.mean(y_te)) ** 2)))
        r2_0 = 1.0 - float(np.sum((y_te - p0) ** 2)) / den
        r2_1 = 1.0 - float(np.sum((y_te - p1) ** 2)) / den
        seq_r2_delta = round(r2_1 - r2_0, 4)

    lr_gain = float(t6["learned_rel_gain_pct"])
    lk_gain = float(t6["causal_lookahead_rel_gain_pct"])
    residual_lookahead_gap_pct = round(lk_gain - lr_gain, 2)

    # Verdict on whether multi-step RL is needed vs DFL/Bandit
    dfl_beats_threshold = bool(t6["pass_criteria"]["criterion_1_rel_gain_ge_3pct"])
    seq_coupling_strong = (residual_lookahead_gap_pct >= 2.0 and retrigger_frac >= 0.45 and dfl_beats_threshold)

    seq_report = {
        "wall_s": round(time.perf_counter() - t0, 2),
        "total_paired_horizon_events": total_paired,
        "short_20s_vs_long_60s_best_action_reversal_rate": round(rev_rate, 4),
        "same_robot_retrigger_fraction": round(retrigger_frac, 4),
        "mean_retrigger_dt_s": round(mean_retrigger_dt, 2),
        "action_conditioned_downstream_stall_r2_gain": seq_r2_delta,
        "best_1step_learned_rel_gain_pct": lr_gain,
        "causal_lookahead_rel_gain_pct": lk_gain,
        "residual_gap_above_1step_learned_pct": residual_lookahead_gap_pct,
        "sequential_smdp_rl_justified_now": bool(seq_coupling_strong),
        "recommendation": (
            "Evaluate constrained event-driven SMDP/Bandit ONLY on remaining multi-step residual gap"
            if seq_coupling_strong else
            "Prefer supervised Cost-Sensitive / DFL / Contextual Bandit (or Causal Lookahead) — DO NOT launch SMDP-PPO/MARL blindly"
        ),
    }
    (CARL_OUT_DIR / "sequential_decision_value_report.json").write_text(json.dumps(seq_report, indent=2), encoding="utf-8")
    seq_md = [
        "# Task 7: Sequential Decision Value & Coupling Report (`IF-CARL-DECISION-VALUE-01`)",
        "",
        f"- 同一事件短期 (`+20s`) vs 长期 (`+60s`) 因果最优动作反转率: **`{100*rev_rate:.1f}%`** (`{short_long_reversals}/{total_paired}`)",
        f"- 同车再次触发恢复占比: **`{100*retrigger_frac:.1f}%`**（平均间隔 `{mean_retrigger_dt:.1f} s`）",
        f"- 动作条件化后续停滞回归 $R^2$ 增益: `{seq_r2_delta:+.4f}`",
        f"- 1-Step 学习代理闭环增益 vs 最强确定性基线: **`{lr_gain:+.2f}%`** | `Causal_Lookahead_M3`: **`{lk_gain:+.2f}%`** | 剩余多步缺口: **`{residual_lookahead_gap_pct:+.2f}%`**",
        f"- 是否证明立即启动序贯 SMDP-PPO 的必要性: **`{seq_coupling_strong}`** -> {seq_report['recommendation']}",
    ]
    (CARL_OUT_DIR / "sequential_decision_value_report.md").write_text("\n".join(seq_md) + "\n", encoding="utf-8")

    # ------------------------------------------------------------------
    # Task 8: Literature Novelty Re-Audit + Final Gate RL Admission Verdict
    # ------------------------------------------------------------------
    print("=== [CARL Task 8] Re-Auditing Problem-Level Novelty & Final Gate RL Verdict ===", flush=True)
    focus_keys = {"Should_I_Replan_ICRA2026", "ExecTimeNet_REMAP_2026", "SJRL_2026", "SADG_2020_ESADG_2026", "BTPG_max_AAAI2026", "Hybrid_RL_MAPF_2025"}
    re_audits = []
    for p in prior_lit.get("papers", []):
        if p["paper_key"] in focus_keys:
            re_audits.append({
                "paper_key": p["paper_key"],
                "citation": p["citation"],
                "local_verified": p["local_verified"],
                "overlap_risk": p["overlap_risk"],
                "carl_scientific_distinction": p["verified_scientific_delta"],
            })
    re_audits.extend([
        {
            "paper_key": "CAPS_TRO2022",
            "citation": "IEEE T-RO 2022 (Congestion-Aware Policy Synthesis)",
            "local_verified": False,
            "overlap_risk": "MEDIUM_HIGH",
            "carl_scientific_distinction": "Learns congestion-to-travel-time probabilistic reservation table (Idea A risk); does NOT adjudicate commitment-window proactive/reactive recovery over {KEEP, SHIFT, REORDER, REROUTE, COOPERATE}.",
        },
        {
            "paper_key": "SCALE_2026_MAPF_TTU",
            "citation": "arXiv 2026 (SCALE Swept Conflict + MAPF-TTU Service Uncertainty)",
            "local_verified": False,
            "overlap_risk": "MEDIUM_HIGH",
            "carl_scientific_distinction": "Handles heterogeneous swept conflict & task-time uncertainty without DFL/counterfactual commitment-window choice across continuous multi-tier recovery actions.",
        },
        {
            "paper_key": "LSMART_CAMAR_2026",
            "citation": "LSMART (arXiv:2602.15721) + CAMAR (AAAI 2026)",
            "local_verified": True,
            "overlap_risk": "BENCHMARK_PLATFORM",
            "carl_scientific_distinction": "LSMART validates 1000-robot lifelong ARGoS ADG scaling without BayLock counterfactual DFL recovery; CAMAR targets low-level continuous MARL rather than high-level discrete recovery arbitration.",
        },
    ])

    novelty_verdict = {
        "program": "IF-CARL-DECISION-VALUE-01",
        "prior_papers_verified": prior_lit["gate_n_verdict"]["all_local_fulltexts_verified"],
        "causal_headroom_confirmed": bool(t1["causal_gain_vs_always_reroute_pct"] >= 3.0 or t6["causal_lookahead_rel_gain_pct"] >= 3.0),
        "learned_surrogate_confirmed": bool(t6["pass_criteria"]["criterion_1_rel_gain_ge_3pct"] and t6["pass_criteria"]["criterion_3_zero_col_and_non_degrade"]),
        "gate_n_status": (
            "GO (Causal Physical-Commitment Multi-Tier Recovery Value Validated)"
            if (t6["pass_criteria"]["criterion_1_rel_gain_ge_3pct"] and t6["pass_criteria"]["criterion_3_zero_col_and_non_degrade"])
            else "CONDITIONAL_GO (Causal Lookahead Headroom Validated; Surrogate Transfer Still In-Progress)"
            if (t1["causal_gain_vs_always_reroute_pct"] >= 3.0 or t6["causal_lookahead_rel_gain_pct"] >= 3.0)
            else "NO-GO (Causal Lookahead Shrinks < +3% After Stripping Future Leaks)"
        ),
        "core_differentiation": re_audits,
    }
    (CARL_OUT_DIR / "carl_novelty_matrix.json").write_text(json.dumps(novelty_verdict, indent=2), encoding="utf-8")
    nov_md = [
        "# Task 8: CARL Problem-Level Literature Novelty Re-Audit",
        "",
        f"> 裁决: **`{novelty_verdict['gate_n_status']}`** · 因果前瞻实证 (`>=3%`): `{novelty_verdict['causal_headroom_confirmed']}` · 样本外学习代理闭环达标: `{novelty_verdict['learned_surrogate_confirmed']}`",
        "",
        "| 核心对照文献 | 原始重叠风险 | CARL 真实机制差异边界 |",
        "|---|---|---|",
    ]
    for r in re_audits:
        nov_md.append(f"| `{r['paper_key']}` ({r['citation']}) | `{r['overlap_risk']}` | {r['carl_scientific_distinction']} |")
    (CARL_OUT_DIR / "carl_novelty_matrix.md").write_text("\n".join(nov_md) + "\n", encoding="utf-8")

    # Final Gate RL Admission Verdict (`CONDITIONAL_HOLD` / `DFL_GO_PPO_HOLD` / `NO-GO`)
    c_all_6 = (
        t6["pass_criteria"]["criterion_1_rel_gain_ge_3pct"]
        and t6["pass_criteria"]["criterion_3_zero_col_and_non_degrade"]
        and t6["pass_criteria"]["criterion_4_multi_map_consistent"]
        and t6["pass_criteria"]["criterion_5_realtime_p95_le_15ms"]
    )
    causal_headroom_exists = (t1["causal_gain_vs_always_reroute_pct"] >= 3.0) or (t6["causal_lookahead_rel_gain_pct"] >= 3.0)
    if c_all_6 and seq_coupling_strong:
        gate_rl = "APPROVED_LIMITED_SMDP_PILOT (Held-Out >=+3%, Safe & Causal Sequential Coupling Proven; Await Research Brain Sign-Off Before PPO/Blind)"
    elif c_all_6:
        gate_rl = "APPROVED_DFL_BANDIT_KEEP_PPO_HOLD (Lightweight DFL/Ranker Passed >=+3% Out-of-Sample & Real-Time; Full PPO Still Prohibited)"
    elif causal_headroom_exists:
        gate_rl = "CONDITIONAL_HOLD (Causal Lookahead Headroom >=+3% Verified, Learned DFL/GBDT Surrogate Not Yet >=+3%; PPO Strictly Forbidden)"
    else:
        gate_rl = "NO-GO (Causal Stochastic Headroom Below +3% Over Strongest Deterministic Baseline; Retain Non-RL Deterministic + Lookahead)"

    e2e_latency = _measure_student_e2e_chain_latency()

    verdict = {
        "program": "IF-CARL-DECISION-VALUE-01",
        "round_2_protocol": "IF-CARL-DAgger-01 (S1)",
        "manifest_intact": ok_manifest,
        "manifest_drifted": drifted,
        "blind_seeds_8001_8010_touched": False,
        "seeds_6005_6007_role": "seen_dev_diagnostic_confirmation (used in Round 1 OOD root-cause inspection; fresh unseen combinations + blind 8001-8010 still required prior to final acceptance)",
        "proactive_h3_statistical_caveat": "n=5,995 online checkpoints are non-independent within episodes/maps; episode-and-map clustered verification scheduled in S2/S3",
        "ppo_marl_trained": False,
        "track_b_mrp_frozen": True,
        "student_e2e_latency_breakdown": e2e_latency,
        "key_findings": {
            "task1_causal_lookahead_gain_vs_always_reroute_pct": t1["causal_gain_vs_always_reroute_pct"],
            "task1_clairvoyant_crn_gain_vs_always_reroute_pct": t1["clairvoyant_gain_vs_always_reroute_pct"],
            "task1b_proactive_h3_f0_to_f3_auroc": t1b.get("h3_early_stall_auroc", {}),
            "task1b_proactive_h5_summary": t1b.get("h5_closed_loop_summary", {}),
            "task2_strongest_det_dev": f"{t2['strongest_deterministic_baseline']} ({t2['strongest_deterministic_comp_rate']})",
            "task3_events_and_episodes": f"{t3_v2.get('v2_total_events', t3['total_events'])} events ({t3['total_events']} v1 + {t3_v2.get('v2_added_proactive_dagger_events', 0)} v2 proactive/DAgger) / {t3['total_independent_episodes']}+ episodes",
            "task4_best_causal_feature_tier": t4["best_tier_by_val_regret"],
            "task5_best_val_model": min(t5["models_full"], key=lambda m: m["val_mean_regret"])["model"],
            "task6_strongest_heldout_det": f"{t6['strongest_heldout_det']} ({t6['strongest_heldout_det_rate']})",
            "task6_best_learned_model": f"{t6['best_learned_model']} ({t6['best_learned_rate']}, {t6['learned_rel_gain_pct']:+.2f}%)",
            "task6_causal_lookahead_heldout": f"{t6['causal_lookahead_rate']} ({t6['causal_lookahead_rel_gain_pct']:+.2f}%)",
            "task6_by_scenario": t6.get("by_scenario_comparison", {}),
            "task6_pass_criteria": t6["pass_criteria"],
            "task7_sequential_rl_justified": seq_coupling_strong,
            "task8_gate_n": novelty_verdict["gate_n_status"],
        },
        "gate_rl_verdict": gate_rl,
    }
    (CARL_OUT_DIR / "gate_rl_admission_verdict.json").write_text(json.dumps(verdict, indent=2), encoding="utf-8")

    sc_lines = []
    for sc_name, sc_vals in t6.get("by_scenario_comparison", {}).items():
        sc_lines.append(
            f"| `{sc_name}` | {100*sc_vals['best_det']:.2f}% | {100*sc_vals['best_learned']:.2f}% | {100*sc_vals['causal_lookahead']:.2f}% |"
        )
    e2e_lines = []
    if e2e_latency.get("measured"):
        for pol_k, lat_v in e2e_latency["by_policy"].items():
            e2e_lines.append(
                f"| `{pol_k}` | {lat_v['detect_extract_p95_ms']:.3f} | {lat_v['selector_p95_ms']:.3f} | "
                f"{lat_v['legality_replan_p95_ms']:.3f} | **{lat_v['e2e_decision_event_p95_ms']:.3f}** | {lat_v['macro_tick_total_p95_ms']:.3f} |"
            )

    v_md = [
        "# Task 8: Final Gate RL Admission Verdict (`IF-CARL-DECISION-VALUE-01` / `IF-CARL-DAgger-01`)",
        "",
        f"> `Task 0` 冻结底座完好: **`{ok_manifest}`** · 盲测 `8001–8010` 触碰: **`False`** · `6005–6007` 角色: **已见诊断确认 (`Seen-Dev`)** · PPO 训练启动: **`False`** · Track B / MRP 冻结: **`True`**",
        "",
        "## 一、全链路 1–8 阶段实证汇总",
        "| 任务阶段 | 核心问题 | 客观实测结论 |",
        "|---|---|---|",
        f"| Task 1 因果完整性 | 剥离未来 RNG/订单/遮挡泄漏后是否仍有收益？ | `Causal_M3_H40 = {t1['causal_gain_vs_always_reroute_pct']:+.2f}%` vs `Clairvoyant_CRN = {t1['clairvoyant_gain_vs_always_reroute_pct']:+.2f}%` |",
        f"| Task 1B 主动窗口审计 | `T-10s/T-5s` 主动介入 vs 被动恢复及 `H3 AUROC` | `AUROC(F0->F3)={t1b.get('h3_early_stall_auroc',{}).get('f0_local',0):.3f}->{t1b.get('h3_early_stall_auroc',{}).get('f3_plus_commit',0):.3f}`（检查点级，待 S3 聚类检验）；因果主动={100*t1b.get('h5_closed_loop_summary',{}).get('Causal_Proactive_Lookahead',{}).get('comp_rate_mean',0):.1f}% vs 被动={100*t1b.get('h5_closed_loop_summary',{}).get('Reactive_Always_REROUTE',{}).get('comp_rate_mean',0):.1f}% |",
        f"| Task 2 强基线重标定 | 同因果观测下谁是最强确定性基线？ | **`{t2['strongest_deterministic_baseline']}`** (`{100*t2['strongest_deterministic_comp_rate']:.2f}%`) |",
        f"| Task 3 恢复数据集 | 多行为策略、整局/簇隔离恢复样本库 | `{t3_v2.get('v2_total_events', t3['total_events'])}` 事件 (`{t3['total_events']}` v1 + `{t3_v2.get('v2_added_proactive_dagger_events', 0)}` proactive/DAgger)，隔离校验=`{t3['cluster_split_strictly_disjoint']}` |",
        f"| Task 4 信息价值 (`H1b`) | `F0 -> F4 / F2P` 零泄漏因果特征对遗憾的影响 | 最优因果特征层级: **`{t4['best_tier_by_val_regret']}`** |",
        f"| Task 5 代价敏感/DFL | `L0-L4` 轻量模型 Val 动作遗憾与延迟 | Val 最低遗憾模型: **`{verdict['key_findings']['task5_best_val_model']}`** |",
        f"| Task 6 诊断确认闭环 | `6005–6007` 5 场景相对最强确定性基线增益？ | **`{t6['best_learned_model']}`**: **`{t6['learned_rel_gain_pct']:+.2f}%`** vs `{t6['strongest_heldout_det']}`; `{t6.get('best_causal_lookahead', 'Causal_Proactive_Lookahead')}`: **`{t6['causal_lookahead_rel_gain_pct']:+.2f}%`** |",
        f"| Task 7 序贯耦合价值 | 1-step DFL 与前瞻缺口及事件耦合度 | 20s vs 60s 反转 `{100*rev_rate:.1f}%`, 剩余多步缺口 `{residual_lookahead_gap_pct:+.2f}%`, SMDP-PPO 必要=`{seq_coupling_strong}` |",
        f"| Task 8 新颖性与准入 | `Gate N` & `Gate RL` 最终裁决 | `Gate N = {novelty_verdict['gate_n_status']}`<br>**`Gate RL = {gate_rl}`** |",
        "",
        "## 二、分场景展开（`6005–6007` 诊断确认集；`8001–8010` 仍严格封存）",
        "| 场景 | 最强确定性基线 | 最优学习策略 | 因果前瞻参考 |",
        "|---|---:|---:|---:|",
        *sc_lines,
        "",
        "## 三、学生策略完整在线决策链端到端延迟拆解（vs 离线 Lookahead 教师）",
        f"> 实测探针场景: `Occluded_Jct_PertIntr`, `MovingAI_Room_24x24` (`seed={e2e_latency.get('probe_seed', 6005)}`)",
        "",
        "| 策略 | 特征+邻域检测 P95 (ms) | 选择器推理 P95 (ms) | 合法性+重规划 P95 (ms) | **单事件全链 E2E P95 (ms)** | 整车队单宏观步 P95 (ms) |",
        "|---|---:|---:|---:|---:|---:|",
        *e2e_lines,
    ]
    (CARL_OUT_DIR / "gate_rl_admission_verdict.md").write_text("\n".join(v_md) + "\n", encoding="utf-8")
    print(f"Saved Task 8 Gate RL verdict -> {CARL_OUT_DIR / 'gate_rl_admission_verdict.md'}", flush=True)


if __name__ == "__main__":
    main()
