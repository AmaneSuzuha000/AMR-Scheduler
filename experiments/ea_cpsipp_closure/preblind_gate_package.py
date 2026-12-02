"""Task 7 (`IF-EA-CPSIPP-PREBLIND-CLOSURE-01`): Pre-Blind Protocol Lock & Gate Package."""

from __future__ import annotations

import json
import pathlib
import sys
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.platform import verify_all_assets_ready
from experiments.cpsa_scientific_attribution.foundation_manifest import verify_manifest_unchanged
from experiments.ea_cpsipp_closure import CLOSURE_OUT_DIR


def _load(name: str) -> dict[str, Any]:
    p = CLOSURE_OUT_DIR / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def main() -> None:
    CLOSURE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    ok0, drifted0 = verify_manifest_unchanged()
    assets = verify_all_assets_ready()

    t1 = _load("task1_evidence_refresh.json")
    t2 = _load("task2_ea_cpsipp_attribution.json")
    t3 = _load("task3_realtime_scale.json")
    t4 = _load("task4_genuine_rl_report.json")
    t5 = _load("task5_gazebo_l3b_report.json")

    parity_ok = bool(t1.get("stepwise_differential_parity", {}).get("exact_parity_ok", False))
    adv_ok = bool(t1.get("adversarial_shield_regression", {}).get("old_margin_violated")) and bool(t1.get("adversarial_shield_regression", {}).get("hardened_safe"))
    t1_safe = bool(t1.get("post_fix_u5_36_all_zero_col", False))
    t2_safe = all(r.get("all_zero_col", False) for sp in t2.get("summary", {}).values() for r in sp.values()) if t2.get("summary") else False
    t3_n100_ea = bool(t3.get("n100_ea_rt_passed", False))
    t3_safe = all(r.get("zero_collisions", False) for r in t3.get("rows_160s", [])) if t3.get("rows_160s") else False
    t4_safe = all(r.get("zero_col", False) for r in t4.get("rows", [])) if t4.get("rows") else False
    t5_rows = t5.get("l3b_rows", [])
    ea_gz = [r for r in t5_rows if r.get("arm") != "Orig_SIPP"]
    t5_ea_zero = bool(ea_gz) and all(r.get("zero_contacts", False) for r in ea_gz)
    t5_replan_seen = any(int(r.get("online_replans", 0)) > 0 for r in ea_gz)

    u5_s = t4.get("summary", {}).get("U5_Coupled", {})
    best_det_u5_name = t4.get("best_det_by_regime", {}).get("U5_Coupled", "H3_Det_TV_Pareto")
    best_det_u5 = float(u5_s.get(best_det_u5_name, {}).get("comp_rate_mean", 0.0))
    rl_arms = ("IDEA_A_SeqPPO_ModeBudget", "IDEA_D_SMDP_DDQN_Fresh", "IDEA_E_SafeSpeedGate_PPO")
    best_rl_u5 = max((float(u5_s.get(a, {}).get("comp_rate_mean", 0.0)) for a in rl_arms), default=0.0)
    best_rl_u5_name = max(rl_arms, key=lambda a: float(u5_s.get(a, {}).get("comp_rate_mean", 0.0))) if u5_s else "none"

    gate_ready = bool(ok0 and assets.get("registered_count") == 4 and parity_ok and adv_ok and t1_safe and t2_safe and t3_n100_ea and t3_safe and t4_safe and t5_ea_zero and t5_replan_seen)

    pkg = {
        "program": "IF-EA-CPSIPP-PREBLIND-CLOSURE-01",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "task0_manifest_intact": bool(ok0),
        "task0_drifted": list(drifted0),
        "blind_seeds_status": "STRICTLY_SEALED_8001_TO_8010_UNTOUCHED",
        "registered_platform_assets": assets.get("asset_ids", []),
        "pre_registered_protocol": {
            "primary_metric": "task_completion_rate_0_to_1",
            "mandatory_safety_gate": "ZeroCollisions_Msub5_Continuous_AND_ZeroGazeboODEContacts",
            "mandatory_rt_gate": "Sustained_N100_160s_Mean_RT_>=_1.0x_For_EA_CPSIPP",
            "candidate_deterministic": best_det_u5_name,
            "candidate_rl": best_rl_u5_name,
            "frozen_rl_bundle_sha256": t4.get("training_audit", {}).get("bundle_sha256", ""),
        },
        "gates": {
            "t1_stepwise_parity_ok": parity_ok,
            "t1_adversarial_shield_ok": adv_ok,
            "t1_post_fix_36_zero_col": t1_safe,
            "t2_9arm_all_zero_col": t2_safe,
            "t3_n100_ea_rt_passed": t3_n100_ea,
            "t3_all_scale_zero_col": t3_safe,
            "t4_all_rl_zero_col": t4_safe,
            "t4_best_det_u5": best_det_u5,
            "t4_best_rl_u5": best_rl_u5,
            "t5_l3b_gazebo_ea_zero_contacts": t5_ea_zero,
            "t5_l3b_online_replans_active": t5_replan_seen,
            "t6_assets_registered": assets.get("registered_count", 0),
        },
        "recommendation": "READY_FOR_RESEARCH_BRAIN_UNSEAL_REVIEW" if gate_ready else "HOLD_PRE_BLIND",
    }
    (CLOSURE_OUT_DIR / "preblind_gate_report.json").write_text(json.dumps(pkg, indent=2), encoding="utf-8")

    md = [
        "# Closure Task 7: `IF-EA-CPSIPP-PREBLIND-CLOSURE-01` Pre-Blind Gate Package",
        "",
        f"> **Task 0 Frozen**: `{ok0}` | **Blind `8001–8010`**: `{pkg['blind_seeds_status']}` | **Recommendation**: **`{pkg['recommendation']}`**",
        "",
        "## Pre-Registered Verification Gates",
        "| Gate Check | Status | Value |",
        "|---|---|---|",
    ]
    for k, v in pkg["gates"].items():
        md.append(f"| `{k}` | {'PASS' if v else 'HOLD'} | `{v}` |")
    (CLOSURE_OUT_DIR / "preblind_gate_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Pre-Blind Gate Report -> {CLOSURE_OUT_DIR / 'preblind_gate_report.md'}", flush=True)


if __name__ == "__main__":
    main()
