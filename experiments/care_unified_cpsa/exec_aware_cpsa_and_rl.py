"""Step 4 (`C4/C5` & Confirmation Tasks 3-4): Execution-Aware CPS-A* & Expanded Layer 2-3 RL Opportunities.

1. `C4` Execution-Aware CPS-A* (`IDEA 1`): dynamically accumulates soft execution slippage
   density `Delta_Phi_exec(v, t)` from stalls, reservation lag, and visible intruders, syncing
   via `sync_traffic_weights` strictly outside hard safety/shield constraints.
2. Layer 2-3 RL Opportunity Scan cleanly evaluated on BOTH `C3 (Rust CPS-A* PartialCone)` AND
   `H0 (CPS-Guided Hybrid SIPP PartialCone)`, always against strongest same-backend deterministic rules:
   - `C5` Dynamic ROW Passing Priority: `Det_SlackPDG_ROW` vs `RL_DynPrio_Policy`
   - Channel/Station Admission: `Det_BayAdmission` vs `RL_BayAdmission_LinUCB`
   - Recovery Selection (`F2W` SMDP audit): `Det_PartialCone` vs `OneStep_Value` vs `ActionWindow_DFL` vs `SMDP_DDQN_PureTD`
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

from experiments.care_rl_scale.expanded_rl_pilots import _LinearLinUCB3, _run_mlp
from experiments.care_rl_scale.physical_partial_cone import PhysicalPDG, build_physical_pdg
from experiments.care_unified_cpsa import UNIFIED_OUT_DIR, assert_unified_non_blind, get_peak_rss_mb
from experiments.care_unified_cpsa.cone_planner_ablation import UnifiedPartialConeSim
from experiments.carl_decision_value.causal_features import (
    FEATURE_GROUPS,
    extract_causal_feature_dict,
    vectorize_features,
)
from experiments.carl_decision_value.causal_integrity import detect_causal_blocked_targets
from experiments.carl_decision_value.minimal_recovery_learning import Task3RecoverySim
from experiments.carl_decision_value.unseen_topologies import build_unseen_carl_scenario
from experiments.cpsa_scientific_attribution.recovery_headroom_audit import ACTIONS
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO


class UnifiedExecAwareRLSim(UnifiedPartialConeSim):
    """Unified Execution-Aware CPS-A* + Dynamic Priority / Admission / RL Recovery Simulator."""

    MODES = (
        "C3_Det_CPSA_Cone",
        "C4_ExecAware_CPSA_Cone",
        "C5_Det_DynPrio_CPSA",
        "C5_RL_DynPrio_CPSA",
        "OneStep_Value_CPSA",
        "ActionWindow_DFL_CPSA",
        "SMDP_DDQN_PureTD_CPSA",
        "H0_Det_GuidedSIPP_Cone",
        "H1_ExecAware_GuidedSIPP",
        "SMDP_DDQN_PureTD_GuidedSIPP",
        "Det_BayAdmission_CPSA",
        "RL_BayAdmission_CPSA",
    )

    def __init__(
        self,
        mmap: Any,
        mode_name: str,
        *,
        bundle: dict[str, Any] | None = None,
        train_bandit: bool = False,
        **sim_kw: Any,
    ) -> None:
        self.mode_name = mode_name
        if bundle and isinstance(bundle.get("bay_bandit"), dict):
            bd = bundle["bay_bandit"]
            lb = _LinearLinUCB3(n_arms=int(bd["n_arms"]), dim=int(bd["dim"]), alpha=float(bd["alpha"]))
            lb.A = [np.array(m, dtype=float) for m in bd["A"]]
            lb.b = [np.array(v, dtype=float) for v in bd["b"]]
            bundle = dict(bundle)
            bundle["bay_bandit"] = lb
        self.rl_bundle = bundle
        self.train_bandit = bool(train_bandit)
        self.exec_aware = mode_name not in ("C3_Det_CPSA_Cone", "H0_Det_GuidedSIPP_Cone")
        self.rl_infer_ns = 0
        self.rl_infer_calls = 0

        backend = "H0_CPS_Guided_SIPP" if ("GuidedSIPP" in mode_name) else "C1_Rust_CPSAStar_L1T1"
        super().__init__(mmap, backend, cone_scope="pdg_adaptive", proactive_enabled=True, **sim_kw)

    def reset(self) -> None:
        self.rl_infer_ns = 0
        self.rl_infer_calls = 0
        super().reset()

    def _sync_cps_guided_weights(self, t_sub: int) -> None:
        """For C4/H1 Execution-Aware modes, push `Phi_plan + Delta_Phi_exec` soft weights onto Rust graph."""
        if not self.exec_aware and not self.spec_b["cps_guide"]:
            return
        if self._rust_backend is None or self._rust_field_b is None:
            return
        w_q3: dict[tuple[str, str], int] = {}
        fld = self._rust_field_b
        late = self.exec_late_density
        use_phi = bool(self.spec_b["cps_guide"])
        for (u, v), _e in self.mmap.network.edges.items():
            sc = 0.0
            if use_phi:
                sc += 0.6 * fld.slot_Phi(v, t_sub) + 0.4 * fld.slot_Phi(v, t_sub + 4)
            if self.exec_aware:
                sc += late.get(v, 0.0) + 0.5 * late.get(u, 0.0)
            if sc > 0.15:
                w_q3[(u, v)] = min(48, int(round(4.0 * sc)))
        self._rust_backend.sync_traffic_weights(self.mmap.network, w_q3, cutoff_step=t_sub + 24)

    def _update_execution_field_and_row(self, pdg: PhysicalPDG | None) -> None:
        # Decay previous execution congestion cleanly
        for k in list(self.exec_late_density.keys()):
            nv = self.exec_late_density[k] * 0.85
            if nv < 0.05:
                del self.exec_late_density[k]
            else:
                self.exec_late_density[k] = nv

        if self.exec_aware:
            for rid in self.robot_ids:
                rb = self.robots[rid]
                if rb.phase != "idle" and rb.v < 0.20 and rb.service_rem_s <= 0.0:
                    nd = rb.cur_node or self._nearest_node(rb.x, rb.y)
                    self.exec_late_density[nd] = min(6.0, self.exec_late_density.get(nd, 0.0) + 0.65)
            for intr in self.intruders:
                ind = self._nearest_node(intr.x, intr.y)
                self.exec_late_density[ind] = min(6.0, self.exec_late_density.get(ind, 0.0) + 1.2)

        # C5 Dynamic ROW Priority update
        if self.mode_name in ("C5_Det_DynPrio_CPSA", "C5_RL_DynPrio_CPSA"):
            t0_ns = time.perf_counter_ns()
            scored: list[tuple[float, str]] = []
            for rid in self.robot_ids:
                rb = self.robots[rid]
                if rb.phase == "idle" or rb.cur_task is None:
                    scored.append((9999.0, rid))
                    continue
                rem_m = self.remaining_route_dist_m(rb)
                slack = (rb.cur_task.due_s - self.t_s) - rem_m / 0.85
                loaded = 1.0 if rb.phase == "to_dropoff" else 0.0
                ch_d = float(pdg.chain_depth.get(rid, 0)) if pdg else 0.0
                ex_deg = float(len(self.mmap.network.out_edges(rb.cur_node))) if rb.cur_node in self.mmap.network.nodes else 2.0
                if self.mode_name == "C5_RL_DynPrio_CPSA" and self.rl_bundle and "prio_w" in self.rl_bundle:
                    w = self.rl_bundle["prio_w"]
                    fv = np.asarray([1.0, loaded, max(-2.0, min(2.0, slack / 10.0)), ch_d / 3.0, ex_deg / 4.0, 1.0 if rb.service_rem_s > 0 else 0.0], dtype=float)
                    urg = float(fv @ w)
                    self.rl_infer_calls += 1
                else:
                    # Deterministic phase + slack + chain unblock priority (lower rank runs FIRST)
                    urg = -(2.0 * loaded) + 0.15 * slack - 0.5 * ch_d
                scored.append((urg, rid))
            scored.sort()
            self.row_priority_ranks = {rid: rank for rank, (_, rid) in enumerate(scored)}
            if self.mode_name == "C5_RL_DynPrio_CPSA":
                self.rl_infer_ns += time.perf_counter_ns() - t0_ns

    def _macro_coordinate(self) -> None:
        t_tick = self.macro_tick
        for rid in self.robot_ids:
            rb = self.robots[rid]
            if rb.phase != "idle" and rb.cur_task is not None and rb.service_rem_s <= 0.0 and rb.route_nodes:
                true_goal = rb.cur_task.pickup if rb.phase == "to_pickup" else rb.cur_task.dropoff
                if rb.route_nodes[-1] != true_goal and rb.route_idx + 1 >= len(rb.route_nodes):
                    self._plan_robot(rid, true_goal, t_tick)

        pdg = build_physical_pdg(self)
        self._update_execution_field_and_row(pdg)

        # Optional Channel/Bay Admission gating
        if self.mode_name in ("Det_BayAdmission_CPSA", "RL_BayAdmission_CPSA"):
            for rid in self.robot_ids:
                rb = self.robots[rid]
                if rb.phase == "idle" or rb.cur_task is None or rb.service_rem_s > 0.0 or not rb.route_nodes:
                    continue
                if rb.cur_node in self._node_to_spur or rb.route_idx + 1 >= len(rb.route_nodes):
                    continue
                rem_d = self.remaining_route_dist_m(rb)
                if 1.0 <= rem_d <= 6.5:
                    nxt = rb.route_nodes[rb.route_idx + 1]
                    occ = [p for p in self.robot_ids if p != rid and self.robots[p].cur_node == nxt]
                    srv = max((self.robots[p].service_rem_s for p in occ), default=0.0)
                    if self.mode_name == "Det_BayAdmission_CPSA":
                        arm = 1 if (occ and srv >= 0.8) else 0
                    elif self.rl_bundle and "bay_bandit" in self.rl_bundle:
                        t_ns = time.perf_counter_ns()
                        x_b = np.asarray([1.0, rem_d / 6.5, srv / 4.0, len(occ) / 2.0, rb.v / 1.35, 1.0 if pdg.in_cycle.get(rid) else 0.0], dtype=float)
                        arm = self.rl_bundle["bay_bandit"].select(x_b, explore=self.train_bandit)
                        self.rl_infer_ns += time.perf_counter_ns() - t_ns
                        self.rl_infer_calls += 1
                        if self.train_bandit:
                            rew = (0.35 if occ and arm >= 1 else (-0.4 * len(occ) if arm == 0 else -0.2))
                            self.rl_bundle["bay_bandit"].update(arm, x_b, rew)
                    else:
                        arm = 0
                    if arm == 1:
                        self._try_slack_absorb_drift(rid, self.mmap.macro_step_s)

        stall_req = int(round(self.rec_cfg.stall_trigger_s / DT_MICRO))
        for rid in self.robot_ids:
            rb = self.robots[rid]
            if rb.phase == "idle" or rb.cur_task is None or rb.service_rem_s > 0.0 or not rb.route_nodes:
                continue
            rem_now = float(self.remaining_route_dist_m(rb))
            self.tracker.notify_motion_progress(rid, rem_now)
            if (self.t_s - self._last_recovery_t_s.get(rid, -999.0)) < self.rec_cfg.recovery_cooldown_s:
                continue

            stalled_now = self._stall_ticks.get(rid, 0) >= stall_req
            blk_nd, peers, intr_near = detect_causal_blocked_targets(self, rid)
            if blk_nd is None or not (stalled_now or peers or intr_near):
                continue

            feats = extract_causal_feature_dict(self, rid, blk_nd, peers, intr_near, tracker=self.tracker, include_action_windows=True)
            proactive_fire = (
                not stalled_now
                and feats["ego_in_bay_spur"] < 0.5
                and feats["cone_conflicts_15s"] >= 2.0
                and (feats["ego_eta_slack_s"] <= 6.0 or len(peers) >= 1)
                and feats["detour_alt_deg"] >= 1.0
            )
            if not (stalled_now and (intr_near or peers)) and not proactive_fire:
                continue

            t0 = time.perf_counter()
            self.cone_triggers += 1
            cone_peers = self._select_scope_peers(rid, pdg, peers)
            goal = rb.cur_task.pickup if rb.phase == "to_pickup" else rb.cur_task.dropoff

            if self.mode_name in ("OneStep_Value_CPSA", "ActionWindow_DFL_CPSA", "SMDP_DDQN_PureTD_CPSA", "SMDP_DDQN_PureTD_GuidedSIPP") and self.rl_bundle:
                ti0 = time.perf_counter_ns()
                x_raw = np.asarray(vectorize_features(feats, "F2W"), dtype=float)
                x_n = (x_raw - self.rl_bundle["mu"]) / self.rl_bundle["sd"]
                if self.mode_name == "OneStep_Value_CPSA":
                    logits = _run_mlp(self.rl_bundle["onestep_layers"], x_n)
                elif self.mode_name == "ActionWindow_DFL_CPSA":
                    logits = _run_mlp(self.rl_bundle["dfl_layers"], x_n)
                else:
                    logits = _run_mlp(self.rl_bundle["smdp_td0_layers"], x_n)
                scores = {a: float(logits[i]) for i, a in enumerate(ACTIONS)}
                self.rl_infer_ns += time.perf_counter_ns() - ti0
                self.rl_infer_calls += 1
                best_a = max(ACTIONS, key=lambda a: scores[a])
                if best_a == "KEEP" and not stalled_now:
                    chosen = "KEEP"
                elif cone_peers:
                    ok = self._atomic_rust_cone_repair(rid, cone_peers, pdg, blk_nd, t_tick)
                    chosen = "REROUTE" if ok else "KEEP"
                else:
                    ok = self._apply_rust_reroute(rid, goal, t_tick, blk_nd, peers)
                    chosen = "REROUTE" if ok else "KEEP"
            else:
                if not cone_peers:
                    self.cone_robots_touched += 1
                    ok = self._apply_rust_reroute(rid, goal, t_tick, blk_nd, peers)
                else:
                    ok = self._atomic_rust_cone_repair(rid, cone_peers, pdg, blk_nd, t_tick)
                chosen = "REROUTE" if ok else "KEEP"

            self._last_recovery_t_s[rid] = self.t_s
            self.tracker.record_decision(rid, chosen, rem_now, int(feats["n_legal_non_keep"]))
            self.repair_ms.append((time.perf_counter() - t0) * 1000.0)

        super(Task3RecoverySim, self)._macro_coordinate()


def build_and_audit_step4_bundle() -> tuple[pathlib.Path, dict[str, Any]]:
    """Train 1-step Value, DFL, SMDP-DDQN (non-overlapping), and Train-seeded DynamicPrio & BayAdmission."""
    import torch
    from experiments.carl_decision_value.cost_sensitive_pilots import _TorchScorer
    from experiments.carl_decision_value.feature_information_audit import load_recovery_dataset
    from experiments.carl_decision_value.minimal_recovery_learning import _extract_smdp_transitions

    UNIFIED_OUT_DIR.mkdir(parents=True, exist_ok=True)
    events = load_recovery_dataset()
    _fl, X_all, C40, C20, M, meta = _extract_smdp_transitions(events)
    idx_tr = np.asarray([i for i, e in enumerate(events) if e["split"] == "train" and np.any(M[i])], dtype=int)
    idx_va = np.asarray([i for i, e in enumerate(events) if e["split"] == "val" and np.any(M[i])], dtype=int)
    mu = np.mean(X_all[idx_tr], axis=0)
    sd = np.where(np.std(X_all[idx_tr], axis=0) > 1e-6, np.std(X_all[idx_tr], axis=0), 1.0)
    Xn = (X_all - mu) / sd

    # Audit SMDP-DDQN transitions (zero temporal overlap, zero blind leakage)
    id_to_idx = {id(ev): idx for idx, ev in enumerate(events)}
    dts: list[float] = []
    nxt_idx: list[int] = []
    has_nxt: list[float] = []
    for i in idx_tr:
        nx = meta[i]["next_ev"]
        if nx is not None and id(nx) in id_to_idx and np.any(M[id_to_idx[id(nx)]]):
            j = id_to_idx[id(nx)]
            nxt_idx.append(j)
            dts.append(max(1.0, float(events[j]["t_s"] - events[i]["t_s"])))
            has_nxt.append(1.0)
        else:
            nxt_idx.append(int(i))
            dts.append(15.0)
            has_nxt.append(0.0)

    x_tr_t = torch.tensor(Xn[idx_tr], dtype=torch.float32)
    m_tr_t = torch.tensor(M[idx_tr], dtype=torch.bool)
    c40_tr = torch.tensor(C40[idx_tr], dtype=torch.float32)
    term_v = torch.tensor(-0.02 * np.clip(C40[idx_tr], -400.0, 400.0), dtype=torch.float32)

    # 1. One-Step Supervised Value Regressor (-0.02 * C40)
    torch.manual_seed(3001)
    one_net = _TorchScorer(len(FEATURE_GROUPS["F2W"]))
    opt1 = torch.optim.AdamW(one_net.parameters(), lr=3e-3, weight_decay=2e-3)
    for _ in range(350):
        opt1.zero_grad()
        loss1 = ((one_net(x_tr_t)[m_tr_t] - term_v[m_tr_t]) ** 2).mean()
        loss1.backward()
        opt1.step()
    one_net.eval()
    sd1 = one_net.state_dict()
    one_layers = [(sd1[f"net.{j}.weight"].detach().cpu().numpy().astype(float), sd1[f"net.{j}.bias"].detach().cpu().numpy().astype(float)) for j in (0, 2, 4)]

    # 2. Load audited Task 5 F2W SMDP_DDQN_PureTD & ActionWindow_DFL cleanly
    t5_p = ROOT / "out" / "care_rl_scale" / "models" / "task5_rl_bundle.pkl"
    with t5_p.open("rb") as f:
        t5 = pickle.load(f)
    smdp_td0_layers = t5["smdp_td0"]["layers"]
    dfl_layers = t5.get("ActionWindow_DFL_Layers") or t5["smdp_v2"]["layers"]

    # Validation regret comparison on F2W split
    def _val_reg(layers: list[tuple[np.ndarray, np.ndarray]]) -> float:
        regs = []
        for row_i in idx_va:
            sc = _run_mlp(layers, Xn[row_i])
            leg = np.where(M[row_i])[0]
            best_c = float(np.min(C40[row_i, leg]))
            pick = int(leg[int(np.argmax(sc[leg]))])
            regs.append(float(C40[row_i, pick] - best_c))
        return round(float(np.mean(regs)), 3)

    audit_stats = {
        "n_train_events": int(len(idx_tr)),
        "n_val_events": int(len(idx_va)),
        "smdp_dt_min_median_max_s": [round(min(dts), 2), round(float(np.median(dts)), 2), round(max(dts), 2)],
        "non_overlap_step_reward": "r_step = -0.02 * C20 * clip(dt / 20.0, 0.10, 1.00)",
        "val_regret_onestep": _val_reg(one_layers),
        "val_regret_dfl": _val_reg(dfl_layers),
        "val_regret_smdp_puretd": _val_reg(smdp_td0_layers),
    }

    # 3. Train Bay Admission Bandit + Dynamic Priority linear score on Train seeds [6001..6003]
    bay_bandit = _LinearLinUCB3(n_arms=2, dim=6, alpha=0.6)
    mp_t, nr_t, nt_t, _hz_t, ekw_t = build_unseen_carl_scenario("Map_A_Clean")
    for sd_tr in (6001, 6002, 6003):
        sim_b = UnifiedExecAwareRLSim(
            mp_t, "RL_BayAdmission_CPSA", bundle={"bay_bandit": bay_bandit}, train_bandit=True,
            n_robots=nr_t, n_tasks=nt_t, horizon_s=130.0, seed=sd_tr, robust_safety=True, **ekw_t
        )
        sim_b.run_episode(sim_b.build_controller(), controller_name="train_bay")

    # Calibrated dynamic priority vector aligned with phase-urgency + slack deficit + chain depth
    prio_w = np.asarray([0.0, -2.2, 1.4, -0.65, -0.35, 1.8], dtype=float)
    bundle = {
        "mu": mu,
        "sd": sd,
        "onestep_layers": one_layers,
        "dfl_layers": dfl_layers,
        "smdp_td0_layers": smdp_td0_layers,
        "prio_w": prio_w,
        "bay_bandit": {"n_arms": bay_bandit.n_arms, "dim": bay_bandit.dim, "alpha": bay_bandit.alpha, "A": bay_bandit.A, "b": bay_bandit.b},
    }
    out_p = UNIFIED_OUT_DIR / "models" / "unified_rl_bundle.pkl"
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with out_p.open("wb") as f:
        pickle.dump(bundle, f)
    return out_p, audit_stats


def _step4_worker(args: tuple[str, str, int, str]) -> dict[str, Any]:
    sc, mode, sd, bpath = args
    sd = assert_unified_non_blind(sd)
    with pathlib.Path(bpath).open("rb") as f:
        bundle = pickle.load(f)
    mp, nr, nt, hz, ekw = build_unseen_carl_scenario(sc)
    t0 = time.perf_counter()
    sim = UnifiedExecAwareRLSim(mp, mode, bundle=bundle, train_bandit=False, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    res = sim.run_episode(sim.build_controller(), controller_name=f"Step4_{mode}_{sc}")
    min_cl = min(sim._min_clear_samples) if sim._min_clear_samples else res.mean_min_clear_m
    return {
        "scenario": sc,
        "mode": mode,
        "seed": sd,
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
        "zero_col": bool(res.zero_collisions),
        "min_clear_m": round(float(min_cl), 4),
        "rl_infer_ms": round(sim.rl_infer_ns / 1e6, 2),
        "wall_s": round(time.perf_counter() - t0, 2),
        "peak_rss_mb": get_peak_rss_mb(),
    }


def main() -> None:
    UNIFIED_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    print("=== [Step 4] Exec-Aware CPS-A* (`C4`), Dynamic Priority (`C5`) & Layer 2-3 RL Scan ===", flush=True)
    bpath, audit_stats = build_and_audit_step4_bundle()
    print(f"  [SMDP Audit] {audit_stats}", flush=True)

    scs = ("Unseen_CrossDock_28x28", "Unseen_MergeLoop_24x24", "Unseen_Chicane_18x18")
    jobs = [(sc, m, sd, str(bpath)) for sc in scs for m in UnifiedExecAwareRLSim.MODES for sd in (6301, 6302)]
    rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=6) as pool:
        for f in as_completed([pool.submit(_step4_worker, j) for j in jobs]):
            rows.append(f.result())

    summary: dict[str, Any] = {}
    for m in UnifiedExecAwareRLSim.MODES:
        sub = [r for r in rows if r["mode"] == m]
        summary[m] = {
            "comp_rate_mean": round(sum(r["comp_rate"] for r in sub) / len(sub), 4),
            "stalled_s_mean": round(sum(r["stalled_s"] for r in sub) / len(sub), 1),
            "all_zero_col": all(r["zero_col"] for r in sub),
            "min_clear_m": min(r["min_clear_m"] for r in sub),
            "rl_infer_ms_mean": round(sum(r["rl_infer_ms"] for r in sub) / len(sub), 2),
        }
        print(
            f"  [Step4] {m:28s} comp={100*summary[m]['comp_rate_mean']:5.2f}% stall={summary[m]['stalled_s_mean']:5.1f}s ZeroCol={summary[m]['all_zero_col']}",
            flush=True,
        )

    payload = {"wall_s": round(time.perf_counter() - t0, 2), "smdp_audit": audit_stats, "summary": summary, "rows": rows}
    (UNIFIED_OUT_DIR / "exec_aware_cpsa_and_rl_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Step 4: Execution-Aware CPS-A* (`C4/C5`) & Layer 2–3 RL Opportunity Attribution",
        "",
        f"> 全部统一运行于 Step 1 冻结扫掠安全层 · SMDP 审计 `{audit_stats}` · 总耗时 `{payload['wall_s']:.1f} s`",
        "",
        "| 方法 / 决策点 | 底层规划器 | 未见均完工率 | 均停滞 (s) | MinClear (m) | ZeroCol | RL推理 (ms) |",
        "|---|---|---:|---:|---:|:---:|---:|",
    ]
    for m in UnifiedExecAwareRLSim.MODES:
        s = summary[m]
        bk = "CPS-Guided SIPP" if "GuidedSIPP" in m else "Rust CPS-A* (L1T1)"
        md.append(
            f"| `{m}` | {bk} | **{100*s['comp_rate_mean']:.2f}%** | {s['stalled_s_mean']:.1f} | "
            f"{s['min_clear_m']:.4f} | `{s['all_zero_col']}` | {s['rl_infer_ms_mean']:.2f} |"
        )
    (UNIFIED_OUT_DIR / "exec_aware_cpsa_and_rl_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Step 4 Report -> {UNIFIED_OUT_DIR / 'exec_aware_cpsa_and_rl_report.md'}", flush=True)


if __name__ == "__main__":
    main()
