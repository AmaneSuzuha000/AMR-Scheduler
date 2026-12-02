"""Task 2: Strong Deterministic Recovery Baselines Expansion under Shared Causal Info.

Benchmarks 8 policies on identical P3.1 executor & causal observation space:
  - Always_REROUTE, P3_1_Default, Strong_Det_Hierarchy
  - Progress_Stall_Selector (progress + stall-duration switching)
  - Queue_Cone_Prop_Rule (deterministic rule using lagged conflict cone + detour capacity)
  - Budgeted_1Branch_Lookahead (compute-capped H=25s, M=1 causal lookahead)
  - Causal_Lookahead_M3 (full M=3, H=40s causal stochastic lookahead)
  - Clairvoyant_CRN_Ref (explicit non-causal reference)
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import json
import pathlib
import sys
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.carl_decision_value import CARL_OUT_DIR, assert_carl_non_blind
from experiments.carl_decision_value.causal_features import extract_causal_feature_dict
from experiments.carl_decision_value.causal_integrity import (
    _pct,
    _paired_stats,
    build_carl_scenario,
    detect_causal_blocked_targets,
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
)
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO


def choose_deterministic_action(
    policy_name: str,
    sim: P3_1_PhysicalRecoverySim,
    rid: str,
    blk_nd: str,
    peers: list[str],
    intr_near: bool,
    feats: dict[str, float],
    t_tick: int,
) -> bool:
    """Apply deterministic causal rule; returns True if an active intervention succeeded."""
    rb = sim.robots[rid]
    if policy_name == "Always_REROUTE":
        return apply_legal_recovery_action(sim, rid, "REROUTE", blk_nd, peers, t_tick)

    if policy_name == "P3_1_Default":
        if apply_legal_recovery_action(sim, rid, "REROUTE", blk_nd, peers, t_tick):
            return True
        return apply_legal_recovery_action(sim, rid, "COOPERATE", blk_nd, peers, t_tick)

    if policy_name == "Strong_Det_Hierarchy":
        if (rb.phase == "to_pickup") and any(sim.robots[p].phase == "to_dropoff" for p in peers):
            if apply_legal_recovery_action(sim, rid, "REORDER", blk_nd, peers, t_tick):
                return True
        if apply_legal_recovery_action(sim, rid, "SHIFT", blk_nd, peers, t_tick):
            return True
        if apply_legal_recovery_action(sim, rid, "REROUTE", blk_nd, peers, t_tick):
            return True
        return apply_legal_recovery_action(sim, rid, "COOPERATE", blk_nd, peers, t_tick)

    if policy_name == "Progress_Stall_Selector":
        # Choose low-disruption SHIFT for fresh transient stalls when detour unneeded; escalate to REROUTE/COOP
        stall_s = feats["stall_s"]
        if stall_s < 6.5 and not intr_near and feats["lagged_res_conflicts_blk"] <= 1.0:
            if apply_legal_recovery_action(sim, rid, "SHIFT", blk_nd, peers, t_tick):
                return True
        if apply_legal_recovery_action(sim, rid, "REROUTE", blk_nd, peers, t_tick):
            return True
        if rb.phase == "to_pickup" and feats["ego_in_bay_spur"] < 0.5:
            if apply_legal_recovery_action(sim, rid, "REORDER", blk_nd, peers, t_tick):
                return True
        return apply_legal_recovery_action(sim, rid, "COOPERATE", blk_nd, peers, t_tick)

    if policy_name == "Queue_Cone_Prop_Rule":
        # Use causal upstream propagation cone & commitment state explicitly
        if feats["ego_in_bay_spur"] > 0.5:
            if apply_legal_recovery_action(sim, rid, "REROUTE", blk_nd, peers, t_tick):
                return True
            return apply_legal_recovery_action(sim, rid, "COOPERATE", blk_nd, peers, t_tick)
        if intr_near or feats["cone_affected_peers_30s"] >= 2.0 or feats["block_chain_depth"] >= 2.0:
            if feats["detour_alt_deg"] >= 1.0 and apply_legal_recovery_action(sim, rid, "REROUTE", blk_nd, peers, t_tick):
                return True
            if apply_legal_recovery_action(sim, rid, "COOPERATE", blk_nd, peers, t_tick):
                return True
        if feats["ego_loaded"] < 0.5 and feats["peer_loaded_ratio"] > 0.5 and feats["ego_eta_slack_s"] > 0.5:
            if apply_legal_recovery_action(sim, rid, "REORDER", blk_nd, peers, t_tick):
                return True
        if apply_legal_recovery_action(sim, rid, "SHIFT", blk_nd, peers, t_tick):
            return True
        return apply_legal_recovery_action(sim, rid, "REROUTE", blk_nd, peers, t_tick)

    raise ValueError(f"Unknown deterministic baseline: {policy_name}")


class StrongBaselineSim(P3_1_PhysicalRecoverySim):
    """Unified simulator running any Task 2 deterministic or budgeted-lookahead baseline."""

    def __init__(self, mmap, policy_name: str, **sim_kw: Any) -> None:
        self.policy_name = policy_name
        self.decision_latencies_ms: list[float] = []
        self.decision_count: int = 0
        rec_cfg = P3_1Config(
            use_bay_spur_lock=True, rq_force_cap1=False, dw_force_cap1=True,
            enable_l2_local_repair=False, enable_l3_coop_recovery=False,
        )
        super().__init__(mmap, rec_cfg, **sim_kw)

    def reset(self) -> None:
        self.decision_latencies_ms = []
        self.decision_count = 0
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
            if rb.phase == "idle" or rb.cur_task is None or rb.service_rem_s > 0.0:
                continue
            if self._stall_ticks.get(rid, 0) < stall_req:
                continue
            if (self.t_s - self._last_recovery_t_s.get(rid, -999.0)) < self.rec_cfg.recovery_cooldown_s:
                continue

            if self.policy_name == "Clairvoyant_CRN_Ref":
                blk_nd, peers, intr_near = self._detect_local_blocked_targets(rid)
            else:
                blk_nd, peers, intr_near = detect_causal_blocked_targets(self, rid)
            if blk_nd is None or not (intr_near or peers):
                continue

            t0 = time.perf_counter()
            self.decision_count += 1
            feats = extract_causal_feature_dict(self, rid, blk_nd, peers, intr_near)

            if self.policy_name in ("Budgeted_1Branch_Lookahead", "Causal_Lookahead_M3", "Clairvoyant_CRN_Ref"):
                is_causal = self.policy_name != "Clairvoyant_CRN_Ref"
                has_stoch = (self.disturb_slow_prob > 1e-6 or self.obs_noise_pos_m > 1e-6 or bool(self.intruders))
                if self.policy_name == "Budgeted_1Branch_Lookahead":
                    hz_r, n_mc, cands = 25.0, 1, ("KEEP", "SHIFT", "REROUTE", "COOPERATE")
                elif self.policy_name == "Causal_Lookahead_M3":
                    hz_r, n_mc, cands = 40.0, (3 if has_stoch else 1), ACTIONS
                else:
                    hz_r, n_mc, cands = 40.0, 1, ACTIONS

                br_sd = (self.seed * 1000003 + self.micro_step * 131 + self.decision_count * 31) & 0x7FFFFFFF
                best_a, best_sc = "KEEP", -1e18
                for act in cands:
                    out = rollout_action_outcome(
                        self, rid, act, blk_nd, peers,
                        rollout_s=hz_r, causal_mode=is_causal, n_mc=n_mc, branch_base_seed=br_sd,
                    )
                    if out.safe and out.score > best_sc:
                        best_sc, best_a = out.score, act
                apply_legal_recovery_action(self, rid, best_a, blk_nd, peers, t_tick)
                self._last_recovery_t_s[rid] = self.t_s
            else:
                if not choose_deterministic_action(self.policy_name, self, rid, blk_nd, peers, intr_near, feats, t_tick):
                    self._last_recovery_t_s[rid] = self.t_s
            self.decision_latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        super(P3_1_PhysicalRecoverySim, self)._macro_coordinate()


def _run_task2_worker(args: tuple[str, str, int]) -> dict[str, Any]:
    sc, pol, sd = args
    mp, nr, nt, hz, ekw = build_carl_scenario(sc)
    t0 = time.perf_counter()
    sim = StrongBaselineSim(mp, pol, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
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
    }


def main() -> None:
    CARL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()
    seeds = [assert_carl_non_blind(s) for s in DEV_SEEDS]
    scenarios = ("Map_A_Perturbed", "Occluded_Jct_Intr", "MovingAI_Room_24x24")
    det_policies = (
        "Always_REROUTE",
        "P3_1_Default",
        "Strong_Det_Hierarchy",
        "Progress_Stall_Selector",
        "Queue_Cone_Prop_Rule",
    )
    lookahead_policies = (
        "Budgeted_1Branch_Lookahead",
        "Causal_Lookahead_M3",
        "Clairvoyant_CRN_Ref",
    )
    all_policies = det_policies + lookahead_policies

    print("=== [CARL Task 2] Expanding Strong Deterministic Recovery Baselines ===", flush=True)
    jobs = [(sc, pol, sd) for sc in scenarios for pol in all_policies for sd in seeds]
    with ProcessPoolExecutor(max_workers=8) as pool:
        rows = list(pool.map(_run_task2_worker, jobs))

    summary: dict[str, Any] = {}
    for pol in all_policies:
        sub = [r for r in rows if r["policy"] == pol]
        summary[pol] = {
            "comp_rate_mean": round(sum(r["comp_rate"] for r in sub) / len(sub), 4),
            "wait_mean": round(sum(r["wait_ratio"] for r in sub) / len(sub), 4),
            "stalled_s_mean": round(sum(r["stalled_s"] for r in sub) / len(sub), 1),
            "ep_wall_s_mean": round(sum(r["ep_wall_s"] for r in sub) / len(sub), 2),
            "p95_ms_max": round(max(r["p95_ms"] for r in sub), 2),
            "all_zero_col": all(r["zero_col"] for r in sub),
            "is_deterministic": pol in det_policies,
        }
        print(
            f"  [{pol:26s}] Comp={100*summary[pol]['comp_rate_mean']:5.2f}% Wait={summary[pol]['wait_mean']:.4f} "
            f"Stall={summary[pol]['stalled_s_mean']:5.1f}s P95={summary[pol]['p95_ms_max']:6.1f}ms Safe={summary[pol]['all_zero_col']}",
            flush=True,
        )

    best_det = max(det_policies, key=lambda p: summary[p]["comp_rate_mean"])
    best_det_rate = summary[best_det]["comp_rate_mean"]
    causal_rate = summary["Causal_Lookahead_M3"]["comp_rate_mean"]
    rel_headroom_pct = round(100.0 * (causal_rate - best_det_rate) / max(1e-6, best_det_rate), 2)
    paired_causal_vs_best_det = _paired_stats(
        [r["comp_rate"] for r in rows if r["policy"] == "Causal_Lookahead_M3"],
        [r["comp_rate"] for r in rows if r["policy"] == best_det],
    )

    payload = {
        "wall_s": round(time.perf_counter() - t_all, 2),
        "scenarios": list(scenarios),
        "seeds": seeds,
        "summary_by_policy": summary,
        "strongest_deterministic_baseline": best_det,
        "strongest_deterministic_comp_rate": best_det_rate,
        "causal_lookahead_rel_gain_over_strongest_det_pct": rel_headroom_pct,
        "paired_causal_vs_best_det": paired_causal_vs_best_det,
        "rows": rows,
    }
    (CARL_OUT_DIR / "strong_baseline_registry.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 2: Strong Deterministic Recovery Baseline Registry (`IF-CARL-DECISION-VALUE-01`)",
        "",
        f"> 总耗时: `{payload['wall_s']:.2f} s` · 最强确定性基线（同因果观测重标定）: **`{best_det}` ({100*best_det_rate:.2f}%)** · `Causal_Lookahead_M3` 相对净增益: **`{rel_headroom_pct:+.2f}%`**",
        "",
        "| 策略 | 类别 | 全场景均完工率 | WaitRatio | StallS (s) | 决策 P95 (ms) | ZeroCol |",
        "|---|---|---:|---:|---:|---:|:---:|",
    ]
    for pol in all_policies:
        s = summary[pol]
        kind = "Deterministic" if s["is_deterministic"] else ("Budgeted Causal" if "Budgeted" in pol else ("Causal M=3" if "Causal" in pol else "Clairvoyant Ref"))
        md.append(
            f"| `{pol}` | {kind} | **{100*s['comp_rate_mean']:.2f}%** | {s['wait_mean']:.4f} | "
            f"{s['stalled_s_mean']:.1f} | {s['p95_ms_max']:.1f} | `{s['all_zero_col']}` |"
        )
    (CARL_OUT_DIR / "strong_baseline_registry.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 2 registry -> {CARL_OUT_DIR / 'strong_baseline_registry.md'}", flush=True)


if __name__ == "__main__":
    main()
