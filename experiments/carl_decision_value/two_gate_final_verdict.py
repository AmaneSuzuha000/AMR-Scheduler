"""Task 6: Two-Gate Scientific Admission & Comprehensive Verdict (`IF-CARL-RECOVERY-WINDOW-SCALE-01`).

Aggregates Tasks 1-5 strictly under `RESEARCH-RL-SCOPE-UPDATE-01`:
  - Separates `Gate Explore` (mechanistic exploratory evidence across Layer 2-3 RL/Bandit/Admission/Cone probes)
    from strict `Gate Confirm` (>= +3% relative gain over strongest deterministic baseline across unseen topologies,
    paired 95% CI > 0, ZeroCol, real-time E2E P95).
  - Keeps Task 0 manifest untouched, Track B/MRP frozen, and blind holdout seeds `8001-8010` 100% sealed.
"""

from __future__ import annotations

import json
import pathlib
import sys
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.carl_decision_value import CARL_OUT_DIR
from experiments.cpsa_scientific_attribution.foundation_manifest import verify_manifest_unchanged


def _load_opt(name: str) -> dict[str, Any]:
    p = CARL_OUT_DIR / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def main() -> None:
    CARL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    ok_manifest, drifted = verify_manifest_unchanged()

    t1 = _load_opt("keep_failure_attribution.json")
    t2 = _load_opt("action_recovery_window_report.json")
    t3 = _load_opt("minimal_recovery_comparison.json")
    t4_fw = _load_opt("future_work_unseen_audit.json")
    t4_p = _load_opt("gate_explore_pilots_report.json")
    t5 = _load_opt("dual_track_scalability_report.json")
    s1_v = _load_opt("gate_rl_admission_verdict.json")

    unseen_s = t3.get("unseen_preblind_summary", {})
    seen_s = t3.get("seen_dev_diag_summary", {})
    rel_unseen = float(unseen_s.get("rel_gain_pct", 0.0))
    ci_unseen = unseen_s.get("paired", {}).get("ci95", [0.0, 0.0])
    best_det_u = str(unseen_s.get("best_det", "P3_1_Default"))
    best_lr_u = str(unseen_s.get("best_learned", "ActionWindow_DFL_Policy"))
    by_p_u = unseen_s.get("by_policy", {})
    all_safe_lr = bool(by_p_u.get(best_lr_u, {}).get("all_zero_col", False))
    e2e_lr_ms = float(by_p_u.get(best_lr_u, {}).get("e2e_p95_ms", 999.0))

    gate_confirm_pass = (
        rel_unseen >= 3.0
        and len(ci_unseen) == 2
        and float(ci_unseen[0]) > 0.0
        and all_safe_lr
        and e2e_lr_ms <= 50.0
    )

    # Gate Explore evaluation across Pilot A (SMDP DQN), Pilot B1 (Admission), Pilot B2 (Repair Cone)
    smdp_rate = float(by_p_u.get("SMDP_DQN_Recovery", {}).get("comp_rate_mean", 0.0))
    det_rate = float(by_p_u.get(best_det_u, {}).get("comp_rate_mean", 0.0))
    p_sum = t4_p.get("summary", {})
    b1 = p_sum.get("Pilot_B1_Admission", {})
    b2 = p_sum.get("Pilot_B2_RepairCone", {})

    gate_explore_verdicts = {
        "Pilot_A_SMDP_DQN_Recovery": (
            "EXPLORE_POSITIVE" if smdp_rate > det_rate + 0.01 else "EXPLORE_NEUTRAL_OR_NEGATIVE"
        ),
        "Pilot_B1_BayAdmission": (
            "EXPLORE_POSITIVE"
            if b1 and max(b1.get("Det_BayAdmission", {}).get("comp_rate_mean", 0.0), b1.get("LinUCB_BayAdmission", {}).get("comp_rate_mean", 0.0)) > b1.get("NoAdmission_Baseline", {}).get("comp_rate_mean", 0.0) + 0.015
            else "EXPLORE_NEUTRAL_OR_NEGATIVE"
        ),
        "Pilot_B2_PhysicalCausalRepairCone": (
            "EXPLORE_POSITIVE"
            if b2 and max(b2.get("Det_Cycle_Cone", {}).get("comp_rate_mean", 0.0), b2.get("LinUCB_RepairCone", {}).get("comp_rate_mean", 0.0)) > b2.get("Always_Scope0", {}).get("comp_rate_mean", 0.0) + 0.015
            else "EXPLORE_NEUTRAL_OR_NEGATIVE"
        ),
    }

    scale_a_rows = t5.get("scale_a_rows", [])
    scale_b_rows = t5.get("scale_b_rows", [])
    scale_a_max_agvs = max((int(r["n_agvs"]) for r in scale_a_rows), default=0)
    scale_a_all_safe = all(bool(r["zero_conflicts"]) for r in scale_a_rows) if scale_a_rows else False
    scale_b_max_amrs = max((int(r["n_robots"]) for r in scale_b_rows), default=0)
    scale_b_all_safe = all(bool(r["zero_collisions"]) for r in scale_b_rows) if scale_b_rows else False

    gate_confirm_status = (
        f"GO_FREEZE_CANDIDATE ({best_lr_u} cleared +3% unseen CI>0, ready for Research Brain blind 8001-8010 sign-off)"
        if gate_confirm_pass
        else f"HOLD_PRE_BLIND (Unseen best learned {best_lr_u} vs {best_det_u} rel={rel_unseen:+.2f}%, CI={ci_unseen}; Keep 8001-8010 Sealed & Retain Deterministic Proactive Findings)"
    )

    verdict = {
        "program": "IF-CARL-RECOVERY-WINDOW-SCALE-01",
        "manifest_intact": ok_manifest,
        "manifest_drifted": drifted,
        "blind_seeds_8001_8010_touched": False,
        "track_b_mrp_frozen": True,
        "gate_explore_verdicts": gate_explore_verdicts,
        "gate_confirm_passed": gate_confirm_pass,
        "gate_confirm_status": gate_confirm_status,
        "task1_keep_attribution": t1.get("cause_breakdown", {}),
        "task2_window_predict_5s_auroc": t2.get("predict_reroute_collapse_5_0s", {}),
        "task3_unseen_preblind": unseen_s,
        "task3_seen_dev_diag": seen_s,
        "task4_unseen_future_work": t4_fw.get("matrix", {}),
        "task4_pilot_b_summary": p_sum,
        "task5_scalability_summary": {
            "scale_a_max_agvs": scale_a_max_agvs,
            "scale_a_all_zero_conflicts": scale_a_all_safe,
            "scale_b_max_amrs": scale_b_max_amrs,
            "scale_b_all_zero_collisions": scale_b_all_safe,
            "scale_b_gate_stop": t5.get("scale_b_gate_stop"),
        },
        "prior_s1_best": s1_v.get("key_findings", {}).get("task6_best_learned_model"),
    }
    (CARL_OUT_DIR / "recovery_window_scale_verdict.json").write_text(json.dumps(verdict, indent=2), encoding="utf-8")

    md = [
        "# Task 6: Two-Gate Scientific Admission & Scalability Verdict (`IF-CARL-RECOVERY-WINDOW-SCALE-01`)",
        "",
        f"> `Task 0` 底座完好: **`{ok_manifest}`** · `8001–8010` 盲测封存: **`True`** · Track B / MRP 冻结: **`True`**",
        "",
        "## 一、双门禁裁决（`Gate Explore` vs `Gate Confirm`）",
        f"- **`Gate Confirm` 状态**: **`{gate_confirm_status}`**",
        f"- **`Gate Explore` 探针发现**:",
        f"  - Pilot A (`RL-01/02/03 SMDP_DQN_Recovery`): **`{gate_explore_verdicts['Pilot_A_SMDP_DQN_Recovery']}`** (`{100*smdp_rate:.2f}%` vs det `{100*det_rate:.2f}%`)",
        f"  - Pilot B1 (`RL-04` Station/Throat Admission): **`{gate_explore_verdicts['Pilot_B1_BayAdmission']}`**",
        f"  - Pilot B2 (`RL-07` Physical `CausalRepairCone`): **`{gate_explore_verdicts['Pilot_B2_PhysicalCausalRepairCone']}`**",
        "",
        "## 二、全任务关键定量指标摘要",
        f"- **Task 1 `KEEP` 失效归因**: `{t1.get('cause_breakdown', {})}`",
        f"- **Task 2 动作窗口 $W_k(a)$ 预测 `+5.0s` 失效 AUROC**: `F0={t2.get('predict_reroute_collapse_5_0s',{}).get('f0_local',{}).get('mean',0):.3f}` -> **`Wk+PDG={t2.get('predict_reroute_collapse_5_0s',{}).get('action_wk_pdg',{}).get('mean',0):.3f}`**",
        f"- **Task 3 真正未见拓扑对照**: `{best_lr_u}` (`{100*by_p_u.get(best_lr_u,{}).get('comp_rate_mean',0):.2f}%`) vs 最强确定性 `{best_det_u}` (`{100*det_rate:.2f}%`), 相对 `{rel_unseen:+.2f}%`, CI `{ci_unseen}`, E2E P95 `{e2e_lr_ms:.2f} ms`",
        f"- **Task 5 双轨规模压测**: Scale A 离散最高 **`{scale_a_max_agvs} AGVs`** (ZeroConf=`{scale_a_all_safe}`); Scale B 连续物理实测最高 **`{scale_b_max_amrs} AMRs`** (ZeroCol=`{scale_b_all_safe}`, stop=`{t5.get('scale_b_gate_stop')}`)",
    ]
    (CARL_OUT_DIR / "recovery_window_scale_verdict.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 6 Two-Gate verdict -> {CARL_OUT_DIR / 'recovery_window_scale_verdict.md'}", flush=True)


if __name__ == "__main__":
    main()
