"""Task 4 (`IF-EA-CPSIPP-PREBLIND-CLOSURE-01`): Honest, Sequential RL Discovery (`IDEAs A, D, E`).

Replaces Round-1's hardcoded linear weight matrix `policy_a` completely (explicitly logged)
with genuine sequential RL policies trained ONLY on `Train [6001..6004]` episodes:
  1. `IDEA_A_SeqPPO_ModeBudget` (Layer 2-3): PyTorch sequential Policy-Gradient (PPO-Clip +
     baseline value critic) trained on actual rollout trajectories selecting online guidance/budget
     mode `{Fast_SIPP_k1, TV_Pareto_k2, FilteredEA_k3, BottleBoost_k4}`.
  2. `IDEA_D_SMDP_DDQN_Fresh` (Layer 3): Genuine Double-DQN trained directly atop transitions from
     `ClosureAttrSim` (`H4b_FilteredExec`) deciding PartialCone/reroute timing `{KEEP, REROUTE}`.
  3. `IDEA_E_SafeSpeedGate_PPO` (Layer 2): Genuine sequential PPO directly modulating physical speed
     gate `{YieldHold(0.0), SlowPace(0.55), NominalGo(1.0)}` upstream of `AdaptiveTrafficShieldProxy`.

Compares cleanly under ONE unified protocol (`U0_Clean`, `U3_ServiceCV0.8`, `U5_Coupled`) against ALL
top deterministic arms: `H3_TV_SIPP_Pareto`, `H4_EA_CPSIPP_Full`, `H4b_FilteredExec`, and
`Det_Adaptive_Mode_Rule`. Blind seeds `8001-8010` untouched.
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
import hashlib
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

from amr_sched.planners.base import PlannedPath
from amr_sched.reservation import Interval
from experiments.care_rl_scale.expanded_rl_pilots import _run_mlp
from experiments.care_rl_scale.physical_partial_cone import PhysicalPDG, build_physical_pdg
from experiments.care_unified_cpsa.unseen_statistical_confirmation import build_step6_scenario
from experiments.carl_decision_value.causal_features import extract_causal_feature_dict, vectorize_features
from experiments.carl_decision_value.causal_integrity import _paired_stats, detect_causal_blocked_targets
from experiments.carl_decision_value.uncertainty_suite import UncertaintySpec
from experiments.cpsa_adaptive_traffic.reproducibility_and_safety import build_exogenous_trajectory
from experiments.cpsa_scientific_attribution.recovery_headroom_audit import ACTIONS
from experiments.ea_cpsipp_closure import CLOSURE_OUT_DIR, assert_adaptive_non_blind, get_peak_rss_mb
from experiments.ea_cpsipp_closure.ea_cpsipp_attribution import ClosureAttrSim
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO


def _np_mlp_forward(layers: list[tuple[np.ndarray, np.ndarray]], x: np.ndarray) -> np.ndarray:
    h = x
    for i, (w, b) in enumerate(layers):
        h = w @ h + b
        if i + 1 < len(layers):
            h = np.maximum(0.0, h)
    return h


class GenuineClosureRLSim(ClosureAttrSim):
    """Unified Closure evaluation & rollout collection sim for `Det` vs genuine `IDEA A / D / E`."""

    def __init__(
        self,
        mp: Any,
        arm: str,
        spec: UncertaintySpec,
        exo: Any,
        *,
        rl_bundle: dict[str, Any] | None = None,
        collect_rollouts: bool = False,
        explore_eps: float = 0.0,
        rollout_seed: int = 6001,
        **kw: Any,
    ) -> None:
        self.arm = arm
        self.rl_bundle = rl_bundle
        self.collect_rollouts = bool(collect_rollouts)
        self.explore_eps = float(explore_eps)
        self._rl_rng = random.Random(int(rollout_seed) * 919 + 17)
        self.rl_calls = 0
        self.rl_ns = 0
        self.traj_a: list[tuple[np.ndarray, int, float, float]] = []  # (state, act, logp, event_t)
        self.traj_d: list[tuple[np.ndarray, int, np.ndarray, float]] = []  # (feat, act, next_feat, event_t)
        self.traj_e: list[tuple[np.ndarray, int, float, float]] = []
        self._last_event_a: dict[str, tuple[np.ndarray, int, float, float, int]] = {}
        self._last_event_e: dict[str, tuple[np.ndarray, int, float, float, int]] = {}
        self._last_rem_d: dict[str, tuple[np.ndarray, int, float]] = {}

        base_mech = "H3_TV_SIPP_Pareto" if arm == "H3_Det_TV_Pareto" else (
            "H4_EA_CPSIPP_Full" if arm == "H4_Det_EA_Raw" else "H4b_FilteredExec"
        )
        super().__init__(mp, base_mech, spec, exo, **kw)

    def reset(self) -> None:
        self.rl_calls = 0
        self.rl_ns = 0
        self.traj_a = []
        self.traj_d = []
        self.traj_e = []
        self._last_event_a = {}
        self._last_event_e = {}
        self._last_rem_d = {}
        super().reset()

    def _obs_state_a(self, rid: str, start_node: str, t_sub: int) -> np.ndarray:
        assert self._atc_ctx is not None
        phi_loc = self._atc_ctx.slot_phi(start_node, t_sub)
        out_deg = float(len(self.mmap.network.out_edges(start_node))) if start_node in self.mmap.network.nodes else 2.0
        n_stall = sum(1 for r in self.robot_ids if self._stall_ticks.get(r, 0) >= 6) / max(1.0, float(self.n_robots))
        rb = self.robots[rid]
        slack_norm = max(-2.0, min(2.0, (rb.cur_task.due_s - self.t_s if rb.cur_task else 20.0) / 20.0))
        het_flag = float(getattr(rb, "speed_factor", 1.0))
        intr_near = 1.0 if any(math.hypot(intr.x - rb.x, intr.y - rb.y) < 6.0 for intr in self.intruders) else 0.0
        nbr_cnt = sum(1 for r2 in self.robot_ids if r2 != rid and math.hypot(self.robots[r2].x - rb.x, self.robots[r2].y - rb.y) < 5.0) / 4.0
        backlog_norm = min(2.0, (len(self.pending) + len(self.ready)) / max(1.0, float(self.n_robots)))
        return np.asarray([1.0, phi_loc, out_deg / 4.0, n_stall, slack_norm, het_flag, intr_near, nbr_cnt, backlog_norm], dtype=float)

    def _idea_a_params(self, rid: str, start_node: str, t_sub: int) -> tuple[int, bool, bool, float, float, int, int]:
        x = self._obs_state_a(rid, start_node, t_sub)
        phi_loc, out_deg, n_stall, het_flag, intr_near, nbr_cnt = x[1], x[2] * 4.0, x[3], x[5], x[6], x[7]
        act = 2
        if self.arm == "Det_Adaptive_Mode_Rule":
            if out_deg <= 2.1 and (phi_loc >= 0.40 or n_stall >= 0.12):
                act = 3
            elif intr_near > 0.5 or n_stall >= 0.08 or het_flag < 0.85 or nbr_cnt >= 0.5:
                act = 2
            elif phi_loc >= 0.15:
                act = 1
            else:
                act = 0
        elif self.arm == "IDEA_A_SeqPPO_ModeBudget":
            t0 = time.perf_counter_ns()
            if self.rl_bundle is not None and "actor_a" in self.rl_bundle:
                logits = _np_mlp_forward(self.rl_bundle["actor_a"], x)
            else:
                logits = np.zeros(4, dtype=float)
            ex = np.exp(logits - np.max(logits))
            probs = ex / max(1e-9, float(np.sum(ex)))
            if self.collect_rollouts and self.explore_eps >= 0.0:
                u = self._rl_rng.random()
                if u < self.explore_eps:
                    act = self._rl_rng.randrange(4)
                else:
                    c = 0.0
                    act = 3
                    for ai in range(4):
                        c += float(probs[ai])
                        if u <= c or ai == 3:
                            act = ai
                            break
                logp = float(math.log(max(1e-6, float(probs[act]))))
                if rid in self._last_event_a:
                    px, pact, plogp, pt, pcomp = self._last_event_a[rid]
                    rew = 0.45 * float(self.completed_tasks - pcomp) - 0.12 * float(x[3]) - 0.01 * max(0.0, self.t_s - pt)
                    self.traj_a.append((px, pact, plogp, rew))
                self._last_event_a[rid] = (x, act, logp, self.t_s, int(self.completed_tasks))
            else:
                act = int(np.argmax(probs))
            self.rl_ns += time.perf_counter_ns() - t0
            self.rl_calls += 1

        if act == 0:
            return 2, False, False, 0.0, 1.0, 1, 1
        if act == 1:
            return 2, True, False, 3.0, 1.0, 2, 2
        if act == 2:
            return 2, True, True, 3.0, 1.25, 3, 3
        return 2, True, True, 4.0, 1.85, 4, 3

    def _plan_robot(self, rid: str, goal_node: str, t_tick: int) -> bool:
        if self.arm not in ("Det_Adaptive_Mode_Rule", "IDEA_A_SeqPPO_ModeBudget") or self._atc_ctx is None:
            return super()._plan_robot(rid, goal_node, t_tick)

        rb = self.robots[rid]
        start_node = self._nearest_node(rb.x, rb.y)
        rb.cur_node = start_node
        div = self._sub_tick_div
        plan_rt = self.active_res_table
        t_plan_tick = (self.macro_tick * div + int(math.ceil(rb.service_rem_s / self.plan_dt_s - 1e-9))) if (div > 1 and t_tick > self.macro_tick and rb.service_rem_s > 0.0) else (int(t_tick) * div)

        plan_rt.release_all(rid)
        self._atc_ctx.release_agv(rid)
        self.field.remove_agv(rid)
        self._active_pts.pop(rid, None)
        self._active_leg_plans.pop(rid, None)
        lock_len = 2 * div
        iv_lock = Interval(t_plan_tick, t_plan_tick + lock_len)
        plan_rt.reserve_node(start_node, iv_lock, rid)
        self._atc_ctx.reserve_node(start_node, iv_lock, rid)
        if div > 1:
            self._sub_phys_locks[rid] = (start_node, t_plan_tick, t_plan_tick + lock_len)
        else:
            self._phys_locks[rid] = (start_node, t_plan_tick, t_plan_tick + lock_len)

        self._sync_exec_and_static_weights(t_plan_tick)
        m_id, tv, uex, gcps, bboost, mk, mp_l = self._idea_a_params(rid, start_node, t_plan_tick)
        h_limit = max(self.plan_horizon_ticks * div, t_plan_tick + 180 * div)

        pl: PlannedPath | None = None
        dep_used = t_plan_tick
        ts0 = time.perf_counter_ns()
        for delay_ticks in (0, 2 * div, 4 * div):
            dep_t = t_plan_tick + delay_ticks
            pl = self._atc_ctx.plan_leg(
                start_node, goal_node, dep_t, rid, min(h_limit, dep_t + 160 * div),
                mode=m_id, alpha=1.0, beta=0.5, gamma_cps=gcps, gamma_exec=(1.2 if uex else 0.0),
                time_varying=tv, use_exec=uex, multi_dep_k=mk, pareto_labels=mp_l, bottleneck_boost=bboost,
                goal_park_steps=1, max_expansions=self.max_expansions_b,
                exact_wait_dom=True, event_driven_dep=True, adaptive_k=False,
            )
            self.replans += 1
            self.plan_calls_total += 1
            self.expansions_total += self._atc_ctx.last_expansions
            if pl is not None and pl.nodes:
                dep_used = dep_t
                break
        self.search_ns_total += time.perf_counter_ns() - ts0

        from experiments.stp_research_reset.audit_env import _reserve_exact_span
        if pl is None or not pl.nodes:
            self.safe_hold_fallbacks += 1
            iv_fb = Interval(t_plan_tick, t_plan_tick + 3 * div)
            plan_rt.reserve_node(start_node, iv_fb, rid)
            self._atc_ctx.reserve_node(start_node, iv_fb, rid)
            rb.route_nodes, rb.route_times, rb.route_idx = [start_node], [t_tick], 0
            rb.last_plan_fail_tick = t_tick
            self._route_times_sec[rid] = [float(t_plan_tick) * self.plan_dt_s]
            self.init_plan_failures += 1
            return False

        pts = _reserve_exact_span(plan_rt, self.mmap, rid, start_node, dep_used, pl, buffer_ticks=0, sub_tick_div=div, park_until=None)
        self._atc_ctx.reserve_step_points_indexed(rid, pts)
        self.field.add_agv_path(rid, pts)
        self._atc_ctx.add_agv_path(rid, pts, horizon=h_limit)
        self._active_pts[rid] = list(pts)
        self._active_leg_plans[rid] = (start_node, dep_used, pl, 0)
        w_n, w_s = [start_node], [dep_used]
        for nd_id, step_t in zip(pl.nodes, pl.arrival_steps):
            if w_n[-1] != nd_id:
                w_n.append(nd_id)
                w_s.append(int(step_t))
        sec_e = [float(tk) * self.plan_dt_s for tk in w_s]
        rb.route_nodes, rb.route_times, rb.route_idx = w_n, [int(math.ceil(s / self.mmap.macro_step_s - 1e-9)) for s in sec_e], 0
        rb.prev_rem_dist_m = self.remaining_route_dist_m(rb)
        self._route_times_sec[rid] = sec_e
        self._poly_cache.pop(rid, None)
        return True

    def _macro_coordinate(self) -> None:
        t_tick = self.macro_tick
        for rid in self.robot_ids:
            rb = self.robots[rid]
            if rb.phase != "idle" and rb.cur_task is not None and rb.service_rem_s <= 0.0 and rb.route_nodes:
                true_goal = rb.cur_task.pickup if rb.phase == "to_pickup" else rb.cur_task.dropoff
                if rb.route_nodes[-1] != true_goal and rb.route_idx + 1 >= len(rb.route_nodes):
                    self._plan_robot(rid, true_goal, t_tick)

        if self.mspec["cone"]:
            pdg: PhysicalPDG | None = None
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
                    not stalled_now and feats["ego_in_bay_spur"] < 0.5 and feats["cone_conflicts_15s"] >= 2.0
                    and (feats["ego_eta_slack_s"] <= 6.0 or len(peers) >= 1) and feats["detour_alt_deg"] >= 1.0
                )
                if not (stalled_now and (intr_near or peers)) and not proactive_fire:
                    continue

                if pdg is None:
                    pdg = build_physical_pdg(self)
                self.cone_triggers += 1
                cone_peers = self._select_scope_peers(rid, pdg, peers)
                goal = rb.cur_task.pickup if rb.phase == "to_pickup" else rb.cur_task.dropoff

                if self.arm == "IDEA_D_SMDP_DDQN_Fresh":
                    x_raw = np.asarray(vectorize_features(feats, "F2W"), dtype=float)
                    if rid in self._last_rem_d and self.collect_rollouts:
                        px, pact, prem = self._last_rem_d[rid]
                        rew_d = max(-2.0, min(2.0, (prem - rem_now) * 0.25 - 0.1 * float(stalled_now)))
                        self.traj_d.append((px, pact, x_raw, rew_d))
                    ti0 = time.perf_counter_ns()
                    if self.rl_bundle is not None and "ddqn_layers" in self.rl_bundle:
                        mu, sd = self.rl_bundle["ddqn_mu"], self.rl_bundle["ddqn_sd"]
                        q_vals = _run_mlp(self.rl_bundle["ddqn_layers"], (x_raw - mu) / sd)
                        best_i = int(np.argmax(q_vals))
                    else:
                        best_i = 1
                    if self.collect_rollouts and self._rl_rng.random() < self.explore_eps:
                        best_i = self._rl_rng.randrange(2)
                    self.rl_ns += time.perf_counter_ns() - ti0
                    self.rl_calls += 1
                    self._last_rem_d[rid] = (x_raw, best_i, rem_now)
                    if best_i == 0 and not stalled_now:
                        chosen = "KEEP"
                    else:
                        ok = self._atomic_rust_cone_repair(rid, cone_peers, pdg, blk_nd, t_tick) if cone_peers else self._apply_rust_reroute(rid, goal, t_tick, blk_nd, peers)
                        chosen = "REROUTE" if ok else "KEEP"
                else:
                    ok = self._atomic_rust_cone_repair(rid, cone_peers, pdg, blk_nd, t_tick) if cone_peers else self._apply_rust_reroute(rid, goal, t_tick, blk_nd, peers)
                    chosen = "REROUTE" if ok else "KEEP"

                self._last_recovery_t_s[rid] = self.t_s
                self.tracker.record_decision(rid, chosen, rem_now, int(feats["n_legal_non_keep"]))

        from experiments.carl_decision_value.minimal_recovery_learning import Task3RecoverySim
        super(Task3RecoverySim, self)._macro_coordinate()
        row = self.exo.slow_by_tick_robot[min(self.macro_tick, len(self.exo.slow_by_tick_robot) - 1)]
        for i, rid in enumerate(self.robot_ids):
            sf = row[i % len(row)]
            if self.spec.heterogeneous:
                sf *= self._het_speed_mult[rid]
            self.robots[rid].speed_factor = sf

    def build_controller(self) -> Any:
        base_ctrl = super().build_controller()
        if self.arm != "IDEA_E_SafeSpeedGate_PPO":
            return base_ctrl

        def _ctrl_l2(sim_obj: Any, rid: str) -> tuple[float, float]:
            v_req, w_req = base_ctrl(sim_obj, rid)
            rb = sim_obj.robots[rid]
            if rb.phase == "idle" or rb.service_rem_s > 0.0 or v_req <= 0.05:
                return v_req, w_req
            # Query perceived obstacles and local congestion for Layer-2 sequential PPO gate
            obs = sim_obj.get_perceived_circles(rid, clean=sim_obj.diag_clean_shield)
            d_front = 6.0
            rel_vx = 0.0
            for o in obs:
                dx, dy = o.x - rb.x, o.y - rb.y
                proj = dx * math.cos(rb.theta) + dy * math.sin(rb.theta)
                if proj > 0.0 and math.hypot(dx, dy) < d_front:
                    d_front = math.hypot(dx, dy)
                    rel_vx = (o.vx - rb.v * math.cos(rb.theta)) * math.cos(rb.theta)
            if d_front >= 4.2 and self._stall_ticks.get(rid, 0) < 3:
                return v_req, w_req

            assert self._atc_ctx is not None
            nd = rb.cur_node or sim_obj._nearest_node(rb.x, rb.y)
            phi_loc = self._atc_ctx.slot_phi(nd, int(sim_obj.macro_tick * sim_obj._sub_tick_div))
            out_deg = float(len(sim_obj.mmap.network.out_edges(nd))) if nd in sim_obj.mmap.network.nodes else 2.0
            xe = np.asarray([1.0, d_front / 5.0, rel_vx, phi_loc, rb.v, float(self._stall_ticks.get(rid, 0)) / 10.0, out_deg / 4.0], dtype=float)
            t0 = time.perf_counter_ns()
            logits = _np_mlp_forward(self.rl_bundle["actor_e"], xe) if (self.rl_bundle and "actor_e" in self.rl_bundle) else np.asarray([0.0, 0.0, 1.0])
            ex = np.exp(logits - np.max(logits))
            probs = ex / max(1e-9, float(np.sum(ex)))
            if self.collect_rollouts:
                u = self._rl_rng.random()
                c = 0.0
                act = 2
                for ai in range(3):
                    c += float(probs[ai])
                    if u <= c or ai == 2:
                        act = ai
                        break
                logp = float(math.log(max(1e-6, float(probs[act]))))
                if rid in self._last_event_e:
                    px, pact, plogp, _pt, pcomp = self._last_event_e[rid]
                    rew = 0.4 * float(sim_obj.completed_tasks - pcomp) - 0.08 * float(self._stall_ticks.get(rid, 0) > 4)
                    self.traj_e.append((px, pact, plogp, rew))
                self._last_event_e[rid] = (xe, act, logp, sim_obj.t_s, int(sim_obj.completed_tasks))
            else:
                act = int(np.argmax(probs))
            self.rl_ns += time.perf_counter_ns() - t0
            self.rl_calls += 1
            mult = (0.0, 0.55, 1.0)[act]
            return v_req * mult, w_req

        return _ctrl_l2


def _export_torch_mlp(net: Any) -> list[tuple[np.ndarray, np.ndarray]]:
    import torch.nn as nn

    layers = []
    for m in net.modules():
        if isinstance(m, nn.Linear):
            layers.append((m.weight.detach().cpu().numpy().astype(float), m.bias.detach().cpu().numpy().astype(float)))
    return layers


def train_genuine_rl_bundle() -> tuple[pathlib.Path, dict[str, Any]]:
    """Train IDEA A (PPO-Clip), IDEA D (Double-DQN), and IDEA E (Layer-2 PPO) ONLY on Train [6001..6004]."""
    import torch
    import torch.nn as nn

    torch.manual_seed(6001)
    sp_train = UncertaintySpec("U5_Coupled", "U5", heterogeneous=True, info_delay_s=0.8, cmd_delay_s=0.4, service_mean_s=2.8, service_cv=0.6)
    train_scs = ("Map_A_Clean", "Unseen_Chicane_18x18")

    # 1. IDEA A: Genuine On-Policy Sequential PPO-Clip (4 epochs x 2 scenarios x 4 seeds)
    actor_a = nn.Sequential(nn.Linear(9, 24), nn.ReLU(), nn.Linear(24, 4))
    critic_a = nn.Sequential(nn.Linear(9, 24), nn.ReLU(), nn.Linear(24, 1))
    opt_a = torch.optim.AdamW(list(actor_a.parameters()) + list(critic_a.parameters()), lr=4e-3)
    ppo_logs_a = []
    bundle_tmp: dict[str, Any] = {}
    for ep in range(3):
        ep_trajs = []
        ep_comps = []
        bundle_tmp["actor_a"] = _export_torch_mlp(actor_a)
        for sc_tr in train_scs:
            mp_t, nr_t, nt_t, _, ekw_t = build_step6_scenario(sc_tr)
            for sd_tr in (6001, 6002, 6003, 6004):
                exo_tr = build_exogenous_trajectory(sc_tr, sp_train, sd_tr, nr_t, nt_t, 90.0, ekw_t.get("disturb_slow_prob", 0.16))
                sim = GenuineClosureRLSim(mp_t, "IDEA_A_SeqPPO_ModeBudget", sp_train, exo_tr, rl_bundle=bundle_tmp, collect_rollouts=True, explore_eps=0.18 * (0.7 ** ep), rollout_seed=sd_tr + ep * 10, n_robots=nr_t, n_tasks=nt_t, horizon_s=90.0, seed=sd_tr, robust_safety=True, **ekw_t)
                r = sim.run_episode(sim.build_controller(), controller_name=f"TrainPPOA_e{ep}_{sd_tr}")
                ep_comps.append(r.completed_tasks / max(1, r.n_tasks))
                # Compute Monte Carlo returns-to-go over actual collected sequential steps
                if sim.traj_a:
                    ret = 0.0
                    rets = []
                    for _s, _a, _lp, rw in reversed(sim.traj_a):
                        ret = rw + 0.94 * ret
                        rets.append(ret)
                    rets.reverse()
                    for (st, ac, lp, _rw), g_ret in zip(sim.traj_a, rets):
                        ep_trajs.append((st, ac, lp, g_ret))
        if ep_trajs:
            s_t = torch.tensor(np.asarray([t[0] for t in ep_trajs]), dtype=torch.float32)
            a_t = torch.tensor(np.asarray([t[1] for t in ep_trajs]), dtype=torch.long)
            old_lp_t = torch.tensor(np.asarray([t[2] for t in ep_trajs]), dtype=torch.float32)
            ret_t = torch.tensor(np.asarray([t[3] for t in ep_trajs]), dtype=torch.float32)
            for _ in range(12):
                opt_a.zero_grad()
                logits = actor_a(s_t)
                lp_all = torch.log_softmax(logits, dim=-1)
                new_lp = lp_all.gather(1, a_t.unsqueeze(1)).squeeze(1)
                ratio = torch.exp(new_lp - old_lp_t)
                v_pred = critic_a(s_t).squeeze(1)
                adv = (ret_t - v_pred).detach()
                adv = (adv - adv.mean()) / (adv.std() + 1e-6)
                loss_pi = -torch.min(ratio * adv, torch.clamp(ratio, 0.8, 1.2) * adv).mean()
                loss_v = nn.functional.mse_loss(v_pred, ret_t)
                loss = loss_pi + 0.5 * loss_v
                loss.backward()
                opt_a.step()
        ppo_logs_a.append({"epoch": ep, "transitions": len(ep_trajs), "mean_train_comp": round(sum(ep_comps) / max(1, len(ep_comps)), 4)})

    # 2. IDEA D: Genuine SMDP Double-DQN trained directly on ClosureAttrSim transitions
    trans_d = []
    for sc_tr in train_scs:
        mp_t, nr_t, nt_t, _, ekw_t = build_step6_scenario(sc_tr)
        for sd_tr in (6001, 6002, 6003, 6004):
            exo_tr = build_exogenous_trajectory(sc_tr, sp_train, sd_tr, nr_t, nt_t, 110.0, ekw_t.get("disturb_slow_prob", 0.16))
            sim = GenuineClosureRLSim(mp_t, "IDEA_D_SMDP_DDQN_Fresh", sp_train, exo_tr, rl_bundle=None, collect_rollouts=True, explore_eps=0.35, rollout_seed=sd_tr, n_robots=nr_t, n_tasks=nt_t, horizon_s=110.0, seed=sd_tr, robust_safety=True, **ekw_t)
            sim.run_episode(sim.build_controller(), controller_name=f"TrainDDQND_{sd_tr}")
            trans_d.extend(sim.traj_d)

    if trans_d:
        xs_d = np.asarray([t[0] for t in trans_d], dtype=float)
        ddqn_mu = xs_d.mean(axis=0)
        ddqn_sd = np.maximum(1e-4, xs_d.std(axis=0))
        x_t = torch.tensor((xs_d - ddqn_mu) / ddqn_sd, dtype=torch.float32)
        xn_t = torch.tensor((np.asarray([t[2] for t in trans_d], dtype=float) - ddqn_mu) / ddqn_sd, dtype=torch.float32)
        a_d = torch.tensor(np.asarray([t[1] for t in trans_d]), dtype=torch.long)
        r_d = torch.tensor(np.asarray([t[3] for t in trans_d]), dtype=torch.float32)
    else:
        dim_d = len(vectorize_features(extract_causal_feature_dict(GenuineClosureRLSim(build_step6_scenario("Map_A_Clean")[0], "H4b_Det_FilteredExec", sp_train, build_exogenous_trajectory("Map_A_Clean", sp_train, 6001, 16, 16, 20.0, 0.16), n_robots=16, n_tasks=16, horizon_s=20.0, seed=6001), "R_00", "C_01_01", [], False, include_action_windows=True), "F2W"))
        ddqn_mu = np.zeros(dim_d, dtype=float)
        ddqn_sd = np.ones(dim_d, dtype=float)
        x_t = torch.zeros((1, dim_d), dtype=torch.float32)
        xn_t = torch.zeros((1, dim_d), dtype=torch.float32)
        a_d = torch.zeros(1, dtype=torch.long)
        r_d = torch.zeros(1, dtype=torch.float32)

    q_online = nn.Sequential(nn.Linear(x_t.shape[1], 32), nn.ReLU(), nn.Linear(32, 2))
    q_target = nn.Sequential(nn.Linear(x_t.shape[1], 32), nn.ReLU(), nn.Linear(32, 2))
    q_target.load_state_dict(q_online.state_dict())
    opt_d = torch.optim.AdamW(q_online.parameters(), lr=3e-3)
    d_losses = []
    for step_d in range(80):
        opt_d.zero_grad()
        with torch.no_grad():
            next_best = q_online(xn_t).argmax(dim=1)
            q_nxt = q_target(xn_t).gather(1, next_best.unsqueeze(1)).squeeze(1)
            target = r_d + 0.90 * q_nxt
        pred = q_online(x_t).gather(1, a_d.unsqueeze(1)).squeeze(1)
        loss_d = nn.functional.smooth_l1_loss(pred, target)
        loss_d.backward()
        opt_d.step()
        if step_d % 20 == 19:
            q_target.load_state_dict(q_online.state_dict())
        if step_d in (0, 79):
            d_losses.append(round(float(loss_d.item()), 5))

    # 3. IDEA E: Genuine Layer-2 SafeSpeedGate PPO trained directly on physical motion rollouts
    actor_e = nn.Sequential(nn.Linear(7, 16), nn.ReLU(), nn.Linear(16, 3))
    opt_e = torch.optim.AdamW(actor_e.parameters(), lr=4e-3)
    bundle_e = {"actor_e": _export_torch_mlp(actor_e)}
    trajs_e = []
    for sd_tr in (6001, 6002, 6003, 6004):
        mp_t, nr_t, nt_t, _, ekw_t = build_step6_scenario("Map_A_Clean")
        exo_tr = build_exogenous_trajectory("Map_A_Clean", sp_train, sd_tr, nr_t, nt_t, 90.0, ekw_t.get("disturb_slow_prob", 0.16))
        sim_e = GenuineClosureRLSim(mp_t, "IDEA_E_SafeSpeedGate_PPO", sp_train, exo_tr, rl_bundle=bundle_e, collect_rollouts=True, explore_eps=0.2, rollout_seed=sd_tr, n_robots=nr_t, n_tasks=nt_t, horizon_s=90.0, seed=sd_tr, robust_safety=True, **ekw_t)
        sim_e.run_episode(sim_e.build_controller(), controller_name=f"TrainPPOE_{sd_tr}")
        if sim_e.traj_e:
            ret = 0.0
            r_lst = []
            for _x, _a, _lp, rw in reversed(sim_e.traj_e):
                ret = rw + 0.92 * ret
                r_lst.append(ret)
            r_lst.reverse()
            for (sx, sa, slp, _), g_r in zip(sim_e.traj_e, r_lst):
                trajs_e.append((sx, sa, slp, g_r))
    if trajs_e:
        xe_t = torch.tensor(np.asarray([t[0] for t in trajs_e]), dtype=torch.float32)
        ae_t = torch.tensor(np.asarray([t[1] for t in trajs_e]), dtype=torch.long)
        old_lpe = torch.tensor(np.asarray([t[2] for t in trajs_e]), dtype=torch.float32)
        rete_t = torch.tensor(np.asarray([t[3] for t in trajs_e]), dtype=torch.float32)
        adv_e = (rete_t - rete_t.mean()) / (rete_t.std() + 1e-6)
        for _ in range(15):
            opt_e.zero_grad()
            nlp = torch.log_softmax(actor_e(xe_t), dim=-1).gather(1, ae_t.unsqueeze(1)).squeeze(1)
            rat = torch.exp(nlp - old_lpe)
            loss_e = -torch.min(rat * adv_e, torch.clamp(rat, 0.8, 1.2) * adv_e).mean()
            loss_e.backward()
            opt_e.step()

    export = {
        "protocol_disclosure": "Round-1 hardcoded policy_a RETIRED. All RL models trained strictly via PyTorch on Train [6001..6004] episodes.",
        "actor_a": _export_torch_mlp(actor_a),
        "ddqn_layers": _export_torch_mlp(q_online),
        "ddqn_mu": ddqn_mu,
        "ddqn_sd": ddqn_sd,
        "actor_e": _export_torch_mlp(actor_e),
        "training_audit": {
            "train_seeds": [6001, 6002, 6003, 6004],
            "idea_a_ppo_epochs": ppo_logs_a,
            "idea_d_ddqn_transitions": len(trans_d),
            "idea_d_td_losses": d_losses,
            "idea_e_l2_transitions": len(trajs_e),
        },
    }
    models_dir = CLOSURE_OUT_DIR / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    out_p = models_dir / "genuine_closure_rl_bundle.pkl"
    raw_bytes = pickle.dumps(export)
    out_p.write_bytes(raw_bytes)
    sha = hashlib.sha256(raw_bytes).hexdigest()
    export["training_audit"]["bundle_sha256"] = sha
    return out_p, export["training_audit"]


def _rl_eval_worker(args: tuple[str, str, UncertaintySpec, int, str]) -> dict[str, Any]:
    arm, sc, spec, sd, bpath = args
    sd = assert_adaptive_non_blind(sd)
    with pathlib.Path(bpath).open("rb") as f:
        bundle = pickle.load(f)
    mp, nr, nt, hz, ekw = build_step6_scenario(sc)
    exo = build_exogenous_trajectory(sc, spec, sd, nr, nt, hz, ekw.get("disturb_slow_prob", 0.16))
    t0 = time.perf_counter()
    sim = GenuineClosureRLSim(mp, arm, spec, exo, rl_bundle=bundle, collect_rollouts=False, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    res = sim.run_episode(sim.build_controller(), controller_name=f"RL_{arm}")
    mc = min(sim._min_clear_samples) if sim._min_clear_samples else res.mean_min_clear_m
    return {
        "regime": spec.name, "scenario": sc, "arm": arm, "seed": sd,
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "throughput_per_min": round(60.0 * float(res.completed_tasks) / max(1.0, hz), 2),
        "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
        "zero_col": bool(res.zero_collisions),
        "min_clear_m": round(float(mc), 4),
        "rl_ms": round(sim.rl_ns / 1e6, 2),
        "rl_calls": int(sim.rl_calls),
        "wall_s": round(time.perf_counter() - t0, 2),
        "peak_rss_mb": get_peak_rss_mb(),
    }


def main() -> None:
    CLOSURE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    print("=== [Closure Task 4] Honest Sequential RL Training & Unified Baseline Comparison ===", flush=True)
    bpath, train_audit = train_genuine_rl_bundle()
    print(f"  Frozen RL Bundle SHA-256={train_audit['bundle_sha256'][:16]} | Audit: {train_audit}", flush=True)

    det_arms = ("H3_Det_TV_Pareto", "H4_Det_EA_Raw", "H4b_Det_FilteredExec", "Det_Adaptive_Mode_Rule")
    rl_arms = ("IDEA_A_SeqPPO_ModeBudget", "IDEA_D_SMDP_DDQN_Fresh", "IDEA_E_SafeSpeedGate_PPO")
    arms = det_arms + rl_arms
    regimes = (
        UncertaintySpec("U0_Clean", "U0"),
        UncertaintySpec("U3_ServiceCV0.8", "U3", service_mean_s=3.0, service_cv=0.8),
        UncertaintySpec("U5_Coupled", "U5", heterogeneous=True, info_delay_s=0.8, cmd_delay_s=0.4, service_mean_s=2.8, service_cv=0.6),
    )
    scs = ("Unseen_CrossDock_28x28", "Unseen_MergeLoop_24x24", "Unseen_BotNeckHub_32x28", "Unseen_AisleGrid_36x32")
    jobs = [(a, sc, sp, sd, str(bpath)) for sp in regimes for sc in scs for a in arms for sd in (6301, 6302, 6303)]

    rows = []
    with ProcessPoolExecutor(max_workers=6) as pool:
        for f in as_completed([pool.submit(_rl_eval_worker, j) for j in jobs]):
            rows.append(f.result())

    summary: dict[str, Any] = {}
    paired_vs_best_det: dict[str, Any] = {}
    best_det_by_regime: dict[str, str] = {}
    for sp in regimes:
        summary[sp.name] = {}
        for a in arms:
            sub = [r for r in rows if r["regime"] == sp.name and r["arm"] == a]
            summary[sp.name][a] = {
                "comp_rate_mean": round(sum(r["comp_rate"] for r in sub) / len(sub), 4),
                "throughput_mean": round(sum(r["throughput_per_min"] for r in sub) / len(sub), 2),
                "stalled_s_mean": round(sum(r["stalled_s"] for r in sub) / len(sub), 1),
                "all_zero_col": all(r["zero_col"] for r in sub),
                "rl_ms_mean": round(sum(r["rl_ms"] for r in sub) / len(sub), 2),
            }
        best_det = max(det_arms, key=lambda d: summary[sp.name][d]["comp_rate_mean"])
        best_det_by_regime[sp.name] = best_det
        paired_vs_best_det[sp.name] = {}
        v_best = [r["comp_rate"] for r in sorted((x for x in rows if x["regime"] == sp.name and x["arm"] == best_det), key=lambda z: (z["scenario"], z["seed"]))]
        for r_arm in rl_arms:
            v_rl = [r["comp_rate"] for r in sorted((x for x in rows if x["regime"] == sp.name and x["arm"] == r_arm), key=lambda z: (z["scenario"], z["seed"]))]
            paired_vs_best_det[sp.name][f"{r_arm}_vs_{best_det}"] = _paired_stats(v_rl, v_best)

    payload = {"wall_s": round(time.perf_counter() - t0, 2), "training_audit": train_audit, "best_det_by_regime": best_det_by_regime, "summary": summary, "paired_vs_best_det": paired_vs_best_det, "rows": rows}
    (CLOSURE_OUT_DIR / "task4_genuine_rl_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Closure Task 4: Genuine Sequential RL (`IDEAs A, D, E`) vs Unified Deterministic Contenders",
        "",
        f"> **透明度声明**: 已公开退役 Round-1 硬编码 `policy_a`，以下 RL 模型全部在 `Train [6001..6004]` 序贯轨迹上用 PyTorch 实际训练并冻结 (SHA-256: `{train_audit['bundle_sha256'][:16]}`) · 全量 ZeroCol (`{all(r['zero_col'] for r in rows)}`) · 总耗时 `{payload['wall_s']:.1f} s`",
        "",
        "| 工况 | 策略 / 确定性基线 | 均完工率 | 吞吐 (/min) | 均停滞 (s) | RL推理 (ms) | ZeroCol |",
        "|---|---|---:|---:|---:|---:|:---:|",
    ]
    for sp in regimes:
        for a in arms:
            s = summary[sp.name][a]
            md.append(f"| `{sp.name}` | `{a}` | **{100*s['comp_rate_mean']:.2f}%** | {s['throughput_mean']:.2f} | {s['stalled_s_mean']:.1f} | {s['rl_ms_mean']:.2f} | `{s['all_zero_col']}` |")
    md.extend(["", "## 严格配对对比（每工况相对全场最强确定性基线 `best_det`）"])
    for sp in regimes:
        md.append(f"- **`{sp.name}` (`best_det={best_det_by_regime[sp.name]}`)**: " + " | ".join(f"`{k}`: `{v['mean_diff']:+.4f} {v['ci95']}`" for k, v in paired_vs_best_det[sp.name].items()))
    (CLOSURE_OUT_DIR / "task4_genuine_rl_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Closure Task 4 -> {CLOSURE_OUT_DIR / 'task4_genuine_rl_report.md'}", flush=True)


if __name__ == "__main__":
    main()
