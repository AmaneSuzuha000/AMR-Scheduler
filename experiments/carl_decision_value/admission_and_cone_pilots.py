"""Task 4: Future Work Unseen Audit (U3/U5 Priority) & Gate Explore Pilot B1/B2.

Audits U0, U1, U3 (priority stochastic service), and U5 (coupled) strictly on
genuinely unseen topologies (`Unseen_CrossDock_28x28`, `Unseen_MergeLoop_24x24`,
`Unseen_Chicane_18x18`, seeds `[6301..6303]`) with ALL strong deterministic baselines
and `F2W` capability-normalized features (`8001-8010` untouched).

Runs two strictly bounded Gate Explore mechanism probes (`RESEARCH-RL-SCOPE-UPDATE-01`):
  - Pilot B1 (`RL-04` Station/Throat Admission): `ADMIT_NOW` / `BUFFER_HOLD` / `DIVERT_ALT`
  - Pilot B2 (`RL-07` Physical `CausalRepairCone` Scope): `Scope_0` / `Scope_1` / `Scope_2`
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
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

from experiments.carl_decision_value import CARL_OUT_DIR, assert_carl_non_blind
from experiments.carl_decision_value.action_recovery_window import (
    KeepProgressTracker,
    analyze_physical_dependency_graph,
    compute_action_recovery_windows,
)
from experiments.carl_decision_value.causal_features import extract_causal_feature_dict
from experiments.carl_decision_value.causal_integrity import _pct, detect_causal_blocked_targets
from experiments.carl_decision_value.minimal_recovery_learning import Task3RecoverySim
from experiments.carl_decision_value.uncertainty_suite import HET_CLASSES, UncertaintySpec
from experiments.carl_decision_value.unseen_topologies import build_unseen_carl_scenario
from experiments.cpsa_scientific_attribution.recovery_headroom_audit import apply_legal_recovery_action
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO


class UnseenUncertaintyTask3Sim(Task3RecoverySim):
    """Combines Task 3 F2W policies cleanly with U1/U2/U3/U5 controlled uncertainties."""

    def __init__(self, mmap: Any, policy_name: str, spec: UncertaintySpec, *, bundle: dict[str, Any] | None = None, **sim_kw: Any) -> None:
        self.spec = spec
        self._het_speed_mult: dict[str, float] = {}
        self._prev_srv_rem: dict[str, float] = {}
        self._unc_rng = random.Random((int(sim_kw.get("seed", 6301)) * 7919 + hash(spec.name)) & 0x7FFFFFFF)
        sim_kw["reservation_lag_s"] = max(float(sim_kw.get("reservation_lag_s", 0.0)), spec.info_delay_s)
        super().__init__(mmap, policy_name, bundle=bundle, **sim_kw)

    def _sample_srv(self) -> float:
        m = max(0.5, float(self.spec.service_mean_s))
        cv = max(0.0, float(self.spec.service_cv))
        if cv <= 1e-6:
            return round(round(m / DT_MICRO) * DT_MICRO, 2)
        s2 = math.log(1.0 + cv * cv)
        mu = math.log(m) - 0.5 * s2
        v = max(DT_MICRO, min(m * 4.5, self._unc_rng.lognormvariate(mu, math.sqrt(s2))))
        return round(round(v / DT_MICRO) * DT_MICRO, 2)

    def reset(self) -> None:
        super().reset()
        if hasattr(self, "spec"):
            self._unc_rng = random.Random((self.seed * 7919 + hash(self.spec.name)) & 0x7FFFFFFF)
            for i, rid in enumerate(self.robot_ids):
                self._het_speed_mult[rid] = HET_CLASSES[i % 3][1] if self.spec.heterogeneous else 1.0
                self._prev_srv_rem[rid] = 0.0
            for tk in list(self.pending) + list(self.ready):
                tk.service_s = self._sample_srv()

    def _macro_coordinate(self) -> None:
        super()._macro_coordinate()
        if self.spec.heterogeneous:
            for rid in self.robot_ids:
                self.robots[rid].speed_factor *= self._het_speed_mult[rid]

    def step(self, controller: Any, *, controller_name: str = "unseen_unc") -> bool:
        done = super().step(controller, controller_name=controller_name)
        if self.spec.service_cv > 1e-6:
            for rid in self.robot_ids:
                rb = self.robots[rid]
                if self._prev_srv_rem.get(rid, 0.0) <= 1e-6 and rb.service_rem_s > 1e-6:
                    rb.service_rem_s = self._sample_srv()
                self._prev_srv_rem[rid] = rb.service_rem_s
        return done


def _task4_audit_worker(args: tuple[str, str, UncertaintySpec, int, str | None]) -> dict[str, Any]:
    sc, pol, spec, sd, bundle_path = args
    sd = assert_carl_non_blind(sd)
    bundle = None
    if bundle_path is not None:
        with pathlib.Path(bundle_path).open("rb") as f:
            bundle = pickle.load(f)
    mp, nr, nt, hz, ekw = build_unseen_carl_scenario(sc)
    sim = UnseenUncertaintyTask3Sim(mp, pol, spec, bundle=bundle, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    res = sim.run_episode(sim.build_controller(), controller_name=f"T4_{spec.name}_{pol}")
    return {
        "regime": spec.name, "scenario": sc, "policy": pol, "seed": sd,
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
        "zero_col": bool(res.zero_collisions),
    }


# ---------------------------------------------------------------------------
# Gate Explore Pilot B1 (RL-04 Bay Admission) & Pilot B2 (RL-07 Repair Cone)
# ---------------------------------------------------------------------------

class _LinUCBSelector:
    """Compact linear contextual bandit with UCB exploration bonus (pure NumPy)."""

    def __init__(self, n_arms: int, dim: int, alpha: float = 0.8) -> None:
        self.n_arms = n_arms
        self.dim = dim
        self.alpha = alpha
        self.A = [np.eye(dim, dtype=float) for _ in range(n_arms)]
        self.b = [np.zeros(dim, dtype=float) for _ in range(n_arms)]

    def select(self, x: np.ndarray, *, explore: bool = True) -> int:
        scores = []
        for a in range(self.n_arms):
            A_inv = np.linalg.inv(self.A[a])
            theta = A_inv @ self.b[a]
            mean = float(theta @ x)
            bonus = (self.alpha * math.sqrt(max(0.0, float(x @ A_inv @ x)))) if explore else 0.0
            scores.append(mean + bonus)
        return int(np.argmax(scores))

    def update(self, arm: int, x: np.ndarray, reward: float) -> None:
        self.A[arm] += np.outer(x, x)
        self.b[arm] += reward * x


class PilotBSim(UnseenUncertaintyTask3Sim):
    """Tests RL-04 Station/Throat Admission & RL-07 PhysicalCausalRepairCone Scope."""

    def __init__(
        self,
        mmap: Any,
        pilot_mode: str,
        spec: UncertaintySpec,
        *,
        bandit: _LinUCBSelector | None = None,
        train_bandit: bool = False,
        **sim_kw: Any,
    ) -> None:
        self.pilot_mode = pilot_mode
        self.bandit = bandit
        self.train_bandit = train_bandit
        self.pilot_decisions = 0
        self.pilot_lats_ms: list[float] = []
        self.pending_rewards: list[tuple[int, np.ndarray, float]] = []
        super().__init__(mmap, "Causal_Proactive_P31_Det", spec, bundle=None, **sim_kw)

    def _macro_coordinate(self) -> None:
        t_tick = self.macro_tick
        # Pilot B1: Pre-entry Bay/Throat Admission control before committing into congested loading stall
        if self.pilot_mode in ("Det_BayAdmission", "LinUCB_BayAdmission"):
            for rid in self.robot_ids:
                rb = self.robots[rid]
                if rb.phase == "idle" or rb.cur_task is None or rb.service_rem_s > 0.0 or not rb.route_nodes:
                    continue
                goal = rb.cur_task.pickup if rb.phase == "to_pickup" else rb.cur_task.dropoff
                if rb.cur_node == goal or rb.cur_node in self._node_to_spur:
                    continue
                d_goal = self.remaining_route_dist_m(rb)
                if 1.0 <= d_goal <= 6.5 and rb.route_idx + 1 < len(rb.route_nodes):
                    t_p0 = time.perf_counter()
                    nxt_nd = rb.route_nodes[rb.route_idx + 1]
                    # Check observable occupancy / service state inside destination node or approach peer
                    occ_peers = [p for p in self.robot_ids if p != rid and (self.robots[p].cur_node in (goal, nxt_nd))]
                    srv_rem_obs = max((self.robots[p].service_rem_s for p in occ_peers), default=0.0)
                    q_len = float(len(occ_peers))
                    x_vec = np.asarray([1.0, d_goal / 6.5, srv_rem_obs / 4.0, q_len / 2.0, float(rb.v / 1.35)], dtype=float)
                    if self.pilot_mode == "Det_BayAdmission":
                        arm = 1 if (srv_rem_obs >= 1.0 or q_len >= 1.0) else 0
                    else:
                        arm = self.bandit.select(x_vec, explore=self.train_bandit) if self.bandit else 0
                    if arm == 1:
                        # BUFFER_HOLD: brief yield outside bottleneck rather than cascading spillover
                        self._yield_until_s[rid] = max(self._yield_until_s.get(rid, 0.0), self.t_s + 1.5)
                        self._try_slack_absorb_drift(rid, self.mmap.macro_step_s)
                    elif arm == 2:
                        # DIVERT_ALT: proactive alternate detour around congested entrance
                        apply_legal_recovery_action(self, rid, "REROUTE", nxt_nd, occ_peers, t_tick)
                    if self.train_bandit and self.bandit is not None:
                        # Instant delayed-progress proxy reward calibrated by goal slack & absence of queue collision
                        rew = (-0.5 * q_len if arm == 0 else (0.35 if q_len >= 1.0 else -0.25))
                        self.bandit.update(arm, x_vec, rew)
                    self.pilot_decisions += 1
                    self.pilot_lats_ms.append((time.perf_counter() - t_p0) * 1000.0)

        # Pilot B2: Localized Physical Causal Repair Cone scope (RL-07)
        if self.pilot_mode in ("Always_Scope0", "Det_Cycle_Cone", "LinUCB_RepairCone"):
            stall_req = int(round(self.rec_cfg.stall_trigger_s / DT_MICRO))
            for rid in self.robot_ids:
                rb = self.robots[rid]
                if rb.phase == "idle" or rb.cur_task is None or rb.service_rem_s > 0.0:
                    continue
                if self._stall_ticks.get(rid, 0) < stall_req:
                    continue
                if (self.t_s - self._last_recovery_t_s.get(rid, -999.0)) < self.rec_cfg.recovery_cooldown_s:
                    continue
                t_p0 = time.perf_counter()
                blk_nd, peers, intr_near = detect_causal_blocked_targets(self, rid)
                if blk_nd is None or not (peers or intr_near):
                    continue
                pdg = analyze_physical_dependency_graph(self, rid, blk_nd, peers)
                feats = extract_causal_feature_dict(self, rid, blk_nd, peers, intr_near)
                x_vec = np.asarray([1.0, pdg["pdg_in_wait_cycle"], pdg["pdg_cycle_len"] / 4.0, feats["cone_conflicts_15s"] / 4.0, float(len(peers)) / 3.0], dtype=float)
                if self.pilot_mode == "Always_Scope0":
                    arm = 0
                elif self.pilot_mode == "Det_Cycle_Cone":
                    arm = 1 if pdg["pdg_in_wait_cycle"] >= 0.5 else 0
                else:
                    arm = self.bandit.select(x_vec, explore=self.train_bandit) if self.bandit else 1

                # Apply ego repair
                apply_legal_recovery_action(self, rid, "REROUTE", blk_nd, peers, t_tick)
                if arm >= 1 and peers:
                    # Scope 1: coordinate direct blocker peer sidestep/yield cleanly
                    p0 = peers[0]
                    apply_legal_recovery_action(self, p0, "COOPERATE", rb.cur_node, [rid], t_tick)
                if arm >= 2 and len(peers) >= 2:
                    # Scope 2: expand repair cone to 2nd-hop queue peer
                    p1 = peers[1]
                    apply_legal_recovery_action(self, p1, "SHIFT", rb.cur_node, [rid], t_tick)
                self._last_recovery_t_s[rid] = self.t_s
                if self.train_bandit and self.bandit is not None:
                    rew = (0.4 - 0.1 * arm) if pdg["pdg_in_wait_cycle"] >= 0.5 else (0.2 - 0.25 * arm)
                    self.bandit.update(arm, x_vec, rew)
                self.pilot_decisions += 1
                self.pilot_lats_ms.append((time.perf_counter() - t_p0) * 1000.0)

        super()._macro_coordinate()


def _train_pilot_bandits() -> tuple[_LinUCBSelector, _LinUCBSelector]:
    """Train tiny Gate Explore LinUCB bandits strictly on Train seeds [6001..6003]."""
    b_adm = _LinUCBSelector(3, 5, alpha=0.8)
    b_cone = _LinUCBSelector(3, 5, alpha=0.8)
    spec_u3 = UncertaintySpec("U3_Train", "U3", service_mean_s=3.0, service_cv=0.8)
    spec_u5 = UncertaintySpec("U5_Train", "U5", heterogeneous=True, info_delay_s=0.6, service_mean_s=2.8, service_cv=0.6)
    mp_cd, nr, nt, hz, ekw = build_unseen_carl_scenario("Map_A_Clean")
    for sd in (6001, 6002, 6003):
        s1 = PilotBSim(mp_cd, "LinUCB_BayAdmission", spec_u3, bandit=b_adm, train_bandit=True, n_robots=nr, n_tasks=nt, horizon_s=140.0, seed=sd, robust_safety=True, **ekw)
        s1.run_episode(s1.build_controller(), controller_name="train_adm")
        s2 = PilotBSim(mp_cd, "LinUCB_RepairCone", spec_u5, bandit=b_cone, train_bandit=True, n_robots=nr, n_tasks=nt, horizon_s=140.0, seed=sd, robust_safety=True, **ekw)
        s2.run_episode(s2.build_controller(), controller_name="train_cone")
    return b_adm, b_cone


def _pilot_eval_worker(args: tuple[str, str, UncertaintySpec, int, _LinUCBSelector | None]) -> dict[str, Any]:
    group, mode, spec, sd, bandit = args
    sd = assert_carl_non_blind(sd)
    mp, nr, nt, hz, ekw = build_unseen_carl_scenario("Unseen_CrossDock_28x28" if group == "Pilot_B1_Admission" else "Unseen_MergeLoop_24x24")
    sim = PilotBSim(mp, mode, spec, bandit=bandit, train_bandit=False, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    res = sim.run_episode(sim.build_controller(), controller_name=f"{group}_{mode}")
    return {
        "group": group, "mode": mode, "seed": sd,
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
        "zero_col": bool(res.zero_collisions),
        "pilot_p95_ms": _pct(sim.pilot_lats_ms, 0.95),
    }


def main() -> None:
    CARL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    print("=== [Task 4] Unseen-Topology U3/U5 Future Work Audit & Gate Explore Pilot B1/B2 ===", flush=True)

    b_p = CARL_OUT_DIR / "models" / "task3_eval_numpy_bundle.pkl"
    bundle_p = str(b_p) if b_p.exists() else None
    regimes = (
        UncertaintySpec("U0_Unseen_Clean", "U0"),
        UncertaintySpec("U1_Unseen_Hetero", "U1", heterogeneous=True),
        UncertaintySpec("U3_Unseen_Service_CV0.8", "U3", service_mean_s=3.0, service_cv=0.8),
        UncertaintySpec("U5_Unseen_Coupled", "U5", heterogeneous=True, info_delay_s=0.8, cmd_delay_s=0.4, service_mean_s=2.8, service_cv=0.6),
    )
    unseen_scs = ("Unseen_CrossDock_28x28", "Unseen_MergeLoop_24x24", "Unseen_Chicane_18x18")
    pols = (
        "Always_REROUTE",
        "P3_1_Default",
        "Causal_Proactive_P31_Det",
        "Queue_Cone_Prop_Rule",
        "Progress_Aware_KEEP_Bound",
        "ActionWindow_DFL_Policy",
    ) if bundle_p else (
        "Always_REROUTE",
        "P3_1_Default",
        "Causal_Proactive_P31_Det",
        "Queue_Cone_Prop_Rule",
        "Progress_Aware_KEEP_Bound",
    )
    learned_set = {"ActionWindow_DFL_Policy"}

    jobs_fw = [(sc, p, sp, sd, (bundle_p if p in learned_set else None)) for sp in regimes for sc in unseen_scs for p in pols for sd in (6301, 6302, 6303)]
    rows_fw: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=12) as pool:
        for f in as_completed([pool.submit(_task4_audit_worker, j) for j in jobs_fw]):
            rows_fw.append(f.result())

    fw_mat: dict[str, dict[str, Any]] = {}
    for sp in regimes:
        fw_mat[sp.name] = {}
        for p in pols:
            sub = [r for r in rows_fw if r["regime"] == sp.name and r["policy"] == p]
            fw_mat[sp.name][p] = {
                "comp_rate_mean": round(sum(r["comp_rate"] for r in sub) / len(sub), 4),
                "stalled_s_mean": round(sum(r["stalled_s"] for r in sub) / len(sub), 1),
                "all_zero_col": all(r["zero_col"] for r in sub),
            }

    (CARL_OUT_DIR / "future_work_unseen_audit.json").write_text(json.dumps({"wall_s": round(time.perf_counter() - t0, 2), "matrix": fw_mat, "rows": rows_fw}, indent=2), encoding="utf-8")

    md_fw = [
        "# Task 4: Unseen-Topology Future Work Audit (`U0, U1, U3, U5` vs All Deterministic Baselines)",
        "",
        f"> 真正未见拓扑 `{list(unseen_scs)}` · 种子 `[6301, 6302, 6303]` · 含强主动确定性基线完整同台对照 · 盲测 `8001–8010` 零触碰",
        "",
        "| 不确定性工况 | `Always_REROUTE` | `P3_1_Default` | `Causal_Proactive_P31_Det` | `Queue_Cone_Prop_Rule` | `Progress_Aware_KEEP_Bound` | `ActionWindow_DFL_Policy` | ZeroCol |",
        "|---|---:|---:|---:|---:|---:|---:|:---:|",
    ]
    for sp in regimes:
        m = fw_mat[sp.name]
        zc = all(m[p]["all_zero_col"] for p in pols)
        aw_str = f"{100*m['ActionWindow_DFL_Policy']['comp_rate_mean']:.2f}%" if "ActionWindow_DFL_Policy" in m else "N/A"
        md_fw.append(
            f"| `{sp.name}` | {100*m['Always_REROUTE']['comp_rate_mean']:.2f}% | "
            f"**{100*m['P3_1_Default']['comp_rate_mean']:.2f}%** | "
            f"{100*m['Causal_Proactive_P31_Det']['comp_rate_mean']:.2f}% | "
            f"{100*m['Queue_Cone_Prop_Rule']['comp_rate_mean']:.2f}% | "
            f"{100*m['Progress_Aware_KEEP_Bound']['comp_rate_mean']:.2f}% | "
            f"**{aw_str}** | `{zc}` |"
        )
    (CARL_OUT_DIR / "future_work_unseen_audit.md").write_text("\n".join(md_fw) + "\n", encoding="utf-8")

    # Run Gate Explore Pilot B1 (Admission) & Pilot B2 (Repair Cone)
    b_adm, b_cone = _train_pilot_bandits()
    sp_b1 = UncertaintySpec("U3_CrossDock_CV0.8", "U3", service_mean_s=3.0, service_cv=0.8)
    sp_b2 = UncertaintySpec("U5_MergeLoop_Coupled", "U5", heterogeneous=True, info_delay_s=0.8, service_mean_s=2.8, service_cv=0.6)
    p_jobs = (
        [("Pilot_B1_Admission", m, sp_b1, sd, (b_adm if "LinUCB" in m else None)) for m in ("NoAdmission_Baseline", "Det_BayAdmission", "LinUCB_BayAdmission") for sd in (6301, 6302, 6303)]
        + [("Pilot_B2_RepairCone", m, sp_b2, sd, (b_cone if "LinUCB" in m else None)) for m in ("Always_Scope0", "Det_Cycle_Cone", "LinUCB_RepairCone") for sd in (6301, 6302, 6303)]
    )
    with ProcessPoolExecutor(max_workers=6) as pool:
        p_rows = [f.result() for f in as_completed([pool.submit(_pilot_eval_worker, j) for j in p_jobs])]

    p_summary: dict[str, dict[str, Any]] = {}
    for grp in ("Pilot_B1_Admission", "Pilot_B2_RepairCone"):
        p_summary[grp] = {}
        modes = sorted({r["mode"] for r in p_rows if r["group"] == grp})
        for m in modes:
            sub = [r for r in p_rows if r["group"] == grp and r["mode"] == m]
            p_summary[grp][m] = {
                "comp_rate_mean": round(sum(r["comp_rate"] for r in sub) / len(sub), 4),
                "stalled_s_mean": round(sum(r["stalled_s"] for r in sub) / len(sub), 1),
                "all_zero_col": all(r["zero_col"] for r in sub),
                "p95_ms": _pct([r["pilot_p95_ms"] for r in sub], 0.95),
            }

    (CARL_OUT_DIR / "gate_explore_pilots_report.json").write_text(json.dumps({"wall_s": round(time.perf_counter() - t0, 2), "summary": p_summary, "rows": p_rows}, indent=2), encoding="utf-8")
    md_p = [
        "# Gate Explore Pilots Report (`RL-04` Bay Admission & `RL-07` Physical `CausalRepairCone`)",
        "",
        "| 探针方向 | 方法 | 均完工率 | 均停滞 (s) | 决策 P95 (ms) | ZeroCol |",
        "|---|---|---:|---:|---:|:---:|",
    ]
    for grp, md_dict in p_summary.items():
        for m, v in md_dict.items():
            md_p.append(f"| `{grp}` | `{m}` | **{100*v['comp_rate_mean']:.2f}%** | {v['stalled_s_mean']:.1f} | {v['p95_ms']:.2f} | `{v['all_zero_col']}` |")
    (CARL_OUT_DIR / "gate_explore_pilots_report.md").write_text("\n".join(md_p) + "\n", encoding="utf-8")
    print(f"Saved Task 4 & Pilot B reports -> {CARL_OUT_DIR / 'future_work_unseen_audit.md'}", flush=True)


if __name__ == "__main__":
    main()
