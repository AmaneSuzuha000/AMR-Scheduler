"""Task 1: Evidence Freeze, Causal Integrity Audit & Clairvoyant Leak Decomposition.

Freezes Task 0-6 prior evidence checksums and decomposes Task 5 CRN Lookahead
(`+4.65%`) into true Causal Stochastic Lookahead vs Clairvoyant Future Info
(RNG bit-stream cloning, unreleased `pending` tasks, occluded non-LOS intruders).
"""

from __future__ import annotations

from collections import deque
from concurrent.futures import ProcessPoolExecutor
import copy
from dataclasses import asdict, dataclass
import hashlib
import json
import math
import pathlib
import random
import statistics
import sys
import time
from typing import Any

import numpy as np
from scipy.stats import wilcoxon

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.carl_decision_value import CARL_OUT_DIR, assert_carl_non_blind
from experiments.cpsa_physical_migration.p3_1_recovery_executor import (
    P3_1Config,
    P3_1_PhysicalRecoverySim,
)
from experiments.cpsa_scientific_attribution.foundation_manifest import (
    DEV_SEEDS,
    OUT_DIR as ATTR_OUT_DIR,
    verify_manifest_unchanged,
)
from experiments.cpsa_scientific_attribution.recovery_headroom_audit import (
    ACTIONS,
    PolicyRecoverySim,
    apply_legal_recovery_action,
    clone_p31_snapshot,
)
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO
from experiments.res_guided_avoidance.metric_world import (
    MetricMap,
    build_grid_metric_map,
    build_occluded_junction_map,
    build_workshop_metric_map,
)


def _sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def freeze_prior_attribution_evidence() -> dict[str, Any]:
    """Seal Task 0-6 scripts and report JSON digests into `prior_evidence_manifest.json`."""
    CARL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    ok, drifted = verify_manifest_unchanged()
    if not ok:
        raise RuntimeError(f"Frozen Task 0 manifest violated before Task 1: {drifted}")

    src_files = sorted((ROOT / "experiments" / "cpsa_scientific_attribution").glob("*.py"))
    out_files = sorted(ATTR_OUT_DIR.glob("*.json"))
    manifest = {
        "program": "IF-CARL-DECISION-VALUE-01",
        "task0_manifest_intact": ok,
        "task0_drifted": drifted,
        "attribution_scripts": {str(p.relative_to(ROOT)).replace("\\", "/"): _sha256_file(p) for p in src_files},
        "attribution_reports": {str(p.relative_to(ROOT)).replace("\\", "/"): _sha256_file(p) for p in out_files},
    }
    (CARL_OUT_DIR / "prior_evidence_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def _is_intruder_causally_visible(sim: P3_1_PhysicalRecoverySim, intr: Any) -> bool:
    """Return True iff at least one active robot observes intruder within 9.0 m and clear LOS."""
    for rid in sim.robot_ids:
        rb = sim.robots[rid]
        if math.hypot(intr.x - rb.x, intr.y - rb.y) <= 9.0:
            if not sim.occluded_los or sim.mmap.has_line_of_sight(rb.x, rb.y, intr.x, intr.y):
                return True
    return False


def detect_causal_blocked_targets(sim: P3_1_PhysicalRecoverySim, rid: str) -> tuple[str | None, list[str], bool]:
    """Strictly causal blocker check honoring 9.0 m range and `occluded_los` sightlines."""
    rb = sim.robots[rid]
    if not rb.route_nodes or rb.route_idx + 1 >= len(rb.route_nodes):
        return None, [], False
    nxt_nd = rb.route_nodes[rb.route_idx + 1]
    n_cur = sim.mmap.network.node(rb.cur_node)
    n_nxt = sim.mmap.network.node(nxt_nd)
    mx, my = 0.5 * (n_cur.x + n_nxt.x), 0.5 * (n_cur.y + n_nxt.y)

    intr_near = False
    for intr in sim.intruders:
        if math.hypot(intr.x - mx, intr.y - my) < 3.0 or math.hypot(intr.x - rb.x, intr.y - rb.y) < 3.0:
            if not sim.occluded_los or sim.mmap.has_line_of_sight(rb.x, rb.y, intr.x, intr.y):
                intr_near = True
                break

    stalled_peers: list[str] = []
    for oid in sim.robot_ids:
        if oid == rid:
            continue
        orb = sim.robots[oid]
        d_peer = math.hypot(orb.x - rb.x, orb.y - rb.y)
        if d_peer > 9.0:
            continue
        if sim.occluded_los and not sim.mmap.has_line_of_sight(rb.x, rb.y, orb.x, orb.y):
            continue
        if d_peer < 3.4 or orb.cur_node == nxt_nd:
            if orb.v < 0.20 or sim._stall_ticks.get(oid, 0) >= 8:
                stalled_peers.append(oid)
    return nxt_nd, stalled_peers, intr_near


def fork_causal_stochastic_snapshot(
    sim: P3_1_PhysicalRecoverySim,
    branch_seed: int,
) -> P3_1_PhysicalRecoverySim:
    """Create strictly CAUSAL snapshot clone stripping future RNG, pending arrivals, and hidden intruders."""
    cl = clone_p31_snapshot(sim)
    # 1. Strip future unreleased tasks (`release_s > now`) so lookahead never peeks future order arrivals
    cl.pending = deque(copy.deepcopy(tk) for tk in sim.pending if tk.release_s <= sim.t_s + 1e-6)
    # 2. Mask out-of-range or occluded obstacles not currently perceived by any robot
    cl.intruders = [copy.deepcopy(intr) for intr in sim.intruders if _is_intruder_causally_visible(sim, intr)]
    # 3. Re-seed independent exogenous disturbance streams (NO bit-copying real `sim.rng` / `sim.py_rng`)
    sd = abs(int(branch_seed)) & 0x7FFFFFFF
    cl.rng = np.random.default_rng(sd)
    cl.py_rng = random.Random(sd)
    return cl


@dataclass(frozen=True)
class RolloutOutcome:
    cost: float
    score: float
    delta_comp: int
    delta_stall_s: float
    rem_dist_m: float
    safe: bool
    wall_ms: float


def rollout_action_outcome(
    sim: P3_1_PhysicalRecoverySim,
    rid: str,
    action: str,
    blk_nd: str,
    peers: list[str],
    *,
    rollout_s: float = 40.0,
    causal_mode: bool = True,
    n_mc: int = 3,
    branch_base_seed: int = 101,
    cont_mode: str = "no_rec",
) -> RolloutOutcome:
    """Evaluate candidate recovery action counterfactually under Causal MC vs Clairvoyant CRN."""
    t0 = time.perf_counter()
    branches = max(1, int(n_mc)) if causal_mode else 1
    scores, costs, comps, stalls, rems = [], [], [], [], []
    all_safe = True

    for b in range(branches):
        if causal_mode:
            cl = fork_causal_stochastic_snapshot(sim, branch_seed=branch_base_seed + b * 7919)
        else:
            cl = clone_p31_snapshot(sim)

        cl.rec_cfg = P3_1Config(
            use_bay_spur_lock=cl.rec_cfg.use_bay_spur_lock,
            rq_force_cap1=cl.rec_cfg.rq_force_cap1,
            dw_force_cap1=cl.rec_cfg.dw_force_cap1,
            enable_l2_local_repair=(cont_mode == "p31_cont"),
            enable_l3_coop_recovery=(cont_mode == "p31_cont"),
        )
        ok = apply_legal_recovery_action(cl, rid, action, blk_nd, peers, cl.macro_tick)
        if not ok:
            return RolloutOutcome(
                cost=1e9, score=-1e9, delta_comp=0, delta_stall_s=0.0, rem_dist_m=0.0, safe=False,
                wall_ms=(time.perf_counter() - t0) * 1000.0,
            )

        base_comp = cl.completed_tasks
        base_col = cl.wall_collisions + cl.peer_collisions + cl.intruder_collisions
        base_stall = cl.total_stalled_micro_steps
        ctrl = cl.build_controller()
        n_micro = int(round(rollout_s / DT_MICRO))
        for _ in range(n_micro):
            if cl.step(ctrl, controller_name=f"MC_{action}"):
                break

        d_col = (cl.wall_collisions + cl.peer_collisions + cl.intruder_collisions) - base_col
        d_comp = int(cl.completed_tasks - base_comp)
        d_stall_s = float((cl.total_stalled_micro_steps - base_stall) * DT_MICRO)
        rem_sum = float(sum(cl.remaining_route_dist_m(cl.robots[r]) for r in cl.robot_ids))
        sc = 100.0 * float(d_comp) - 0.5 * d_stall_s - 0.1 * rem_sum - 10000.0 * float(d_col)
        if d_col > 0:
            all_safe = False
        scores.append(sc)
        costs.append(-sc)
        comps.append(d_comp)
        stalls.append(d_stall_s)
        rems.append(rem_sum)

    wall_ms = (time.perf_counter() - t0) * 1000.0
    return RolloutOutcome(
        cost=float(sum(costs) / len(costs)),
        score=float(sum(scores) / len(scores)),
        delta_comp=int(round(sum(comps) / len(comps))),
        delta_stall_s=float(sum(stalls) / len(stalls)),
        rem_dist_m=float(sum(rems) / len(rems)),
        safe=all_safe,
        wall_ms=wall_ms,
    )


class CausalAuditSim(P3_1_PhysicalRecoverySim):
    """Unified simulator running Always_REROUTE, P3_1_Default, Causal_Lookahead, or Clairvoyant_CRN."""

    def __init__(
        self,
        mmap: MetricMap,
        policy_mode: str,
        *,
        n_mc: int = 3,
        rollout_s: float = 40.0,
        **sim_kw: Any,
    ) -> None:
        self.policy_mode = policy_mode
        self.n_mc = n_mc
        self.rollout_s = rollout_s
        self.decision_latencies_ms: list[float] = []
        self.decision_count: int = 0
        rec_cfg = P3_1Config(
            use_bay_spur_lock=True,
            rq_force_cap1=False,
            dw_force_cap1=True,
            enable_l2_local_repair=False,
            enable_l3_coop_recovery=False,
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

            # Causal observation vs clairvoyant check
            use_causal_obs = self.policy_mode != "Clairvoyant_CRN_H40"
            if use_causal_obs:
                blk_nd, peers, intr_near = detect_causal_blocked_targets(self, rid)
            else:
                blk_nd, peers, intr_near = self._detect_local_blocked_targets(rid)
            if blk_nd is None or not (intr_near or peers):
                continue

            t_dec0 = time.perf_counter()
            self.decision_count += 1
            if self.policy_mode == "Always_REROUTE":
                if not apply_legal_recovery_action(self, rid, "REROUTE", blk_nd, peers, t_tick):
                    self._last_recovery_t_s[rid] = self.t_s
            elif self.policy_mode == "P3_1_Default":
                if not apply_legal_recovery_action(self, rid, "REROUTE", blk_nd, peers, t_tick):
                    if not apply_legal_recovery_action(self, rid, "COOPERATE", blk_nd, peers, t_tick):
                        self._last_recovery_t_s[rid] = self.t_s
            elif self.policy_mode in ("Causal_Lookahead_M3_H40", "Clairvoyant_CRN_H40"):
                causal_flag = self.policy_mode == "Causal_Lookahead_M3_H40"
                has_stoch = (
                    self.disturb_slow_prob > 1e-6
                    or self.obs_noise_pos_m > 1e-6
                    or self.reservation_dropout > 1e-6
                    or bool(self.intruders)
                )
                eff_mc = (self.n_mc if has_stoch else 1) if causal_flag else 1
                br_seed = (self.seed * 1000003 + self.micro_step * 131 + self.decision_count * 31) & 0x7FFFFFFF
                best_act, best_sc = "KEEP", -1e18
                for act in ACTIONS:
                    out = rollout_action_outcome(
                        self, rid, act, blk_nd, peers,
                        rollout_s=self.rollout_s,
                        causal_mode=causal_flag,
                        n_mc=eff_mc,
                        branch_base_seed=br_seed,
                    )
                    if out.safe and out.score > best_sc:
                        best_sc, best_act = out.score, act
                apply_legal_recovery_action(self, rid, best_act, blk_nd, peers, t_tick)
                self._last_recovery_t_s[rid] = self.t_s
            self.decision_latencies_ms.append((time.perf_counter() - t_dec0) * 1000.0)

        super(P3_1_PhysicalRecoverySim, self)._macro_coordinate()


def _paired_stats(a_vals: list[float], b_vals: list[float]) -> dict[str, Any]:
    diffs = [a - b for a, b in zip(a_vals, b_vals)]
    if not diffs:
        return {"mean_diff": 0.0, "ci95": [0.0, 0.0], "wilcoxon_p": 1.0}
    arr = np.asarray(diffs, dtype=float)
    rng = np.random.default_rng(12345)
    n = len(arr)
    boots = sorted(float(np.mean(arr[rng.integers(0, n, size=n)])) for _ in range(2000))
    p_val = 1.0
    if np.any(np.abs(arr) > 1e-12):
        try:
            p_val = float(wilcoxon(arr, zero_method="wilcox", alternative="two-sided").pvalue)
        except Exception:
            p_val = 1.0
    return {
        "mean_diff": round(float(np.mean(arr)), 4),
        "ci95": [round(boots[int(0.025 * 2000)], 4), round(boots[int(0.975 * 2000)], 4)],
        "wilcoxon_p": round(p_val, 5),
        "n_pairs": len(diffs),
    }


def _pct(vals: list[float], q: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))
    return round(float(s[idx]), 2)


def build_carl_scenario(sc: str) -> tuple[MetricMap, int, int, float, dict[str, Any]]:
    """Shared deterministic scenario builder for CARL Tasks 1-6 (strictly isolated from MetricMap pickling)."""
    if sc == "Map_A_Clean":
        return build_grid_metric_map("Map_A", cell_m=2.6), 8, 16, 180.0, {}
    if sc == "Map_A_Perturbed":
        return build_grid_metric_map("Map_A", cell_m=2.6), 8, 16, 180.0, dict(
            disturb_slow_prob=0.18, obs_noise_pos_m=0.08, obs_noise_vel_mps=0.10, reservation_lag_s=0.5, reservation_dropout=0.10
        )
    if sc == "Map_A_HeavyPert":
        return build_grid_metric_map("Map_A", cell_m=2.6), 8, 16, 180.0, dict(
            disturb_slow_prob=0.25, obs_noise_pos_m=0.10, obs_noise_vel_mps=0.12, reservation_lag_s=0.6, reservation_dropout=0.15
        )
    if sc == "Occluded_Jct_Intr":
        return build_occluded_junction_map(cell_m=2.6), 6, 12, 180.0, dict(n_intruders=2, occluded_los=True)
    if sc == "Occluded_Jct_PertIntr":
        return build_occluded_junction_map(cell_m=2.6), 6, 12, 180.0, dict(
            n_intruders=2, occluded_los=True, disturb_slow_prob=0.16, obs_noise_pos_m=0.06, reservation_lag_s=0.4
        )
    if sc == "Workshop_Clean":
        return build_workshop_metric_map(), 8, 16, 300.0, {}
    if sc == "Map_B_Perturbed":
        return build_grid_metric_map("Map_B", cell_m=2.6), 8, 16, 180.0, dict(
            disturb_slow_prob=0.20, obs_noise_pos_m=0.08, obs_noise_vel_mps=0.10, reservation_lag_s=0.5, reservation_dropout=0.10
        )
    if sc in ("MovingAI_Warehouse_40x40", "MovingAI_Room_24x24"):
        from experiments.cpsa_scientific_attribution.external_benchmark_pilot import (
            _build_or_load_movingai_benchmarks,
            lift_movingai_to_metric_map,
        )
        for bname, grid, _pairs in _build_or_load_movingai_benchmarks():
            if bname == sc:
                mp = lift_movingai_to_metric_map(grid, cell_m=2.6, half_width_m=1.40)
                nr = 12 if "Warehouse" in sc else 10
                nt = 24 if "Warehouse" in sc else 20
                return mp, nr, nt, 220.0, dict(disturb_slow_prob=0.18, obs_noise_pos_m=0.06)
    raise ValueError(f"Unknown scenario: {sc}")


def _run_task1_episode_worker(args: tuple[str, str, int]) -> dict[str, Any]:
    sc, md_name, sd = args
    mp, nr, nt, hz, ekw = build_carl_scenario(sc)
    t_ep0 = time.perf_counter()
    sim = CausalAuditSim(mp, md_name, n_mc=3, rollout_s=40.0, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    res = sim.run_episode(sim.build_controller(), controller_name=md_name)
    wall_s = time.perf_counter() - t_ep0
    return {
        "scenario": sc, "mode": md_name, "seed": sd,
        "completed": int(res.completed_tasks), "total_tasks": int(res.n_tasks),
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "wait_ratio": round(float(res.wait_ratio), 4),
        "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
        "zero_col": bool(res.zero_collisions),
        "ep_wall_s": round(wall_s, 2),
        "n_decisions": int(sim.decision_count),
        "p50_ms": _pct(sim.decision_latencies_ms, 0.50),
        "p95_ms": _pct(sim.decision_latencies_ms, 0.95),
        "p99_ms": _pct(sim.decision_latencies_ms, 0.99),
        "latencies_ms": sim.decision_latencies_ms,
    }


def main() -> None:
    CARL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()
    manifest = freeze_prior_attribution_evidence()

    # Exact provenance check on topo4 same_pickup_dropoff
    t2_json = json.loads((ATTR_OUT_DIR / "workshop_topo4_closure_report.json").read_text(encoding="utf-8"))
    topo4_rows = t2_json.get("topo4_rows", [])
    topo4_same_pu_do = {
        "narrow_spine_counts": sorted({int(r.get("same_pickup_dropoff_tasks", -1)) for r in topo4_rows}),
        "total_tasks": sorted({int(r.get("total_tasks", -1)) for r in topo4_rows}),
        "meaning": "Per-task pickup == dropoff node coincidence in narrow_spine discrete->physical station mapping (4..7 of 21 tasks), distinct from prior P4 cross_wing_yard 21/21 summary.",
    }

    seeds = [assert_carl_non_blind(sd) for sd in DEV_SEEDS]  # [6001, 6002, 6003]
    ma = build_grid_metric_map("Map_A", cell_m=2.6)
    om = build_occluded_junction_map(cell_m=2.6)
    wm = build_workshop_metric_map()
    suites = [
        ("Map_A_Perturbed", ma, 8, 16, 180.0, dict(disturb_slow_prob=0.18, obs_noise_pos_m=0.08, obs_noise_vel_mps=0.10, reservation_lag_s=0.5, reservation_dropout=0.10)),
        ("Occluded_Jct_Intr", om, 6, 12, 180.0, dict(n_intruders=2, occluded_los=True)),
        ("Workshop_Clean", wm, 8, 16, 300.0, {}),
    ]

    # Step 1: Horizon & Causal vs Clairvoyant Snapshot Audit (Map_A + OccJct + Workshop)
    print("=== [CARL Task 1.1] Matched-Snapshot Horizon (40s vs 60s) & Future-Leak Audit ===", flush=True)
    snap_pairs: list[dict[str, Any]] = []
    for sc, mp, nr, nt, hz, ekw in suites:
        for sd in seeds:
            sim = P3_1_PhysicalRecoverySim(mp, P3_1Config(), n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
            ctrl = sim.build_controller()
            sim.reset()
            micro_k = 0
            cap = 0
            stall_req = int(round(sim.rec_cfg.stall_trigger_s / DT_MICRO))
            while sim.t_s < hz and cap < 4:
                if sim.step(ctrl, controller_name="SnapCap"):
                    break
                micro_k += 1
                if micro_k % 4 != 0:
                    continue
                for rid in sim.robot_ids:
                    rb = sim.robots[rid]
                    if rb.phase != "idle" and rb.cur_task is not None and rb.service_rem_s <= 0.0 and sim._stall_ticks.get(rid, 0) == stall_req:
                        blk_nd, peers, intr_near = detect_causal_blocked_targets(sim, rid)
                        if blk_nd is not None and (intr_near or peers):
                            br_sd = (sd * 1000003 + micro_k * 131 + cap * 31) & 0x7FFFFFFF
                            c40, clr40, c60 = {}, {}, {}
                            for act in ACTIONS:
                                o_c40 = rollout_action_outcome(sim, rid, act, blk_nd, peers, rollout_s=40.0, causal_mode=True, n_mc=3, branch_base_seed=br_sd)
                                o_clr = rollout_action_outcome(sim, rid, act, blk_nd, peers, rollout_s=40.0, causal_mode=False, n_mc=1, branch_base_seed=br_sd)
                                o_c60 = rollout_action_outcome(sim, rid, act, blk_nd, peers, rollout_s=60.0, causal_mode=True, n_mc=3, branch_base_seed=br_sd)
                                c40[act] = asdict(o_c40)
                                clr40[act] = asdict(o_clr)
                                c60[act] = asdict(o_c60)
                            best_c40 = max((a for a, v in c40.items() if v["safe"] and v["score"] > -1e8), key=lambda k: c40[k]["score"], default="KEEP")
                            best_clr = max((a for a, v in clr40.items() if v["safe"] and v["score"] > -1e8), key=lambda k: clr40[k]["score"], default="KEEP")
                            best_c60 = max((a for a, v in c60.items() if v["safe"] and v["score"] > -1e8), key=lambda k: c60[k]["score"], default="KEEP")
                            snap_pairs.append({
                                "scenario": sc, "seed": sd, "t_s": round(sim.t_s, 2), "rid": rid,
                                "n_unreleased_pending": sum(1 for tk in sim.pending if tk.release_s > sim.t_s + 1e-6),
                                "n_total_intruders": len(sim.intruders),
                                "n_visible_intruders": sum(1 for intr in sim.intruders if _is_intruder_causally_visible(sim, intr)),
                                "best_causal_40": best_c40, "best_clairvoyant_40": best_clr, "best_causal_60": best_c60,
                                "agree_causal_vs_clr": best_c40 == best_clr,
                                "agree_40_vs_60": best_c40 == best_c60,
                            })
                            cap += 1
                            if cap >= 4:
                                break

    # Verify exogenous stream order invariance cleanly at a representative snapshot
    order_invariant_ok = True
    try:
        sm0 = P3_1_PhysicalRecoverySim(ma, P3_1Config(), n_robots=8, n_tasks=16, horizon_s=180.0, seed=6001, disturb_slow_prob=0.18, robust_safety=True)
        c0 = sm0.build_controller()
        sm0.reset()
        pre_rng = copy.deepcopy(sm0.rng.bit_generator.state)
        for _ in range(40):
            sm0.step(c0, controller_name="OrdChk")
        post_rng_before = copy.deepcopy(sm0.rng.bit_generator.state)
        _ = fork_causal_stochastic_snapshot(sm0, branch_seed=99999)
        post_rng_after = copy.deepcopy(sm0.rng.bit_generator.state)
        order_invariant_ok = (post_rng_before["state"] == post_rng_after["state"]) and (pre_rng["state"] != post_rng_after["state"])
    except Exception:
        order_invariant_ok = False

    # Step 2: Closed-Loop Causal Lookahead vs Clairvoyant CRN vs Baselines (parallel across isolated workers)
    print("=== [CARL Task 1.2] Closed-Loop Causal Stochastic Lookahead (`M=3, H=40s`) vs Clairvoyant CRN ===", flush=True)
    modes = ("Always_REROUTE", "P3_1_Default", "Causal_Lookahead_M3_H40", "Clairvoyant_CRN_H40")
    jobs = [(sc, md_name, sd) for sc, *_ in suites for md_name in modes for sd in seeds]
    with ProcessPoolExecutor(max_workers=8) as pool:
        raw_eps = list(pool.map(_run_task1_episode_worker, jobs))
    for sc, *_ in suites:
        for md_name in modes:
            sub = [r for r in raw_eps if r["scenario"] == sc and r["mode"] == md_name]
            print(
                f"  [{sc:18s} | {md_name:24s}] Comp={sum(r['comp_rate'] for r in sub)/len(sub)*100:5.1f}% "
                f"Wall={sum(r['ep_wall_s'] for r in sub)/len(sub):6.2f}s P95={max(r['p95_ms'] for r in sub):6.1f}ms Safe={sum(r['zero_col'] for r in sub)}/{len(sub)}",
                flush=True,
            )

    overall: dict[str, Any] = {}
    for md_name in modes:
        sub = [r for r in raw_eps if r["mode"] == md_name]
        all_lats = [v for r in sub for v in r["latencies_ms"]]
        overall[md_name] = {
            "comp_rate_mean": round(sum(r["comp_rate"] for r in sub) / len(sub), 4),
            "wait_mean": round(sum(r["wait_ratio"] for r in sub) / len(sub), 4),
            "stalled_s_mean": round(sum(r["stalled_s"] for r in sub) / len(sub), 1),
            "ep_wall_s_mean": round(sum(r["ep_wall_s"] for r in sub) / len(sub), 2),
            "all_zero_col": all(r["zero_col"] for r in sub),
            "lat_p50_ms": _pct(all_lats, 0.50),
            "lat_p95_ms": _pct(all_lats, 0.95),
            "lat_p99_ms": _pct(all_lats, 0.99),
        }

    base_det = overall["Always_REROUTE"]["comp_rate_mean"]
    causal_gain_pct = round(100.0 * (overall["Causal_Lookahead_M3_H40"]["comp_rate_mean"] - base_det) / max(1e-6, base_det), 2)
    clair_gain_pct = round(100.0 * (overall["Clairvoyant_CRN_H40"]["comp_rate_mean"] - base_det) / max(1e-6, base_det), 2)

    paired_causal_vs_det = _paired_stats(
        [r["comp_rate"] for r in raw_eps if r["mode"] == "Causal_Lookahead_M3_H40"],
        [r["comp_rate"] for r in raw_eps if r["mode"] == "Always_REROUTE"],
    )
    paired_clair_vs_det = _paired_stats(
        [r["comp_rate"] for r in raw_eps if r["mode"] == "Clairvoyant_CRN_H40"],
        [r["comp_rate"] for r in raw_eps if r["mode"] == "Always_REROUTE"],
    )
    paired_causal_vs_clair = _paired_stats(
        [r["comp_rate"] for r in raw_eps if r["mode"] == "Causal_Lookahead_M3_H40"],
        [r["comp_rate"] for r in raw_eps if r["mode"] == "Clairvoyant_CRN_H40"],
    )

    agree_c_clr = sum(1 for s in snap_pairs if s["agree_causal_vs_clr"]) / max(1, len(snap_pairs))
    agree_40_60 = sum(1 for s in snap_pairs if s["agree_40_vs_60"]) / max(1, len(snap_pairs))

    # Strip heavyweight per-decision raw arrays before JSON serialization
    raw_clean = [{k: v for k, v in r.items() if k != "latencies_ms"} for r in raw_eps]
    report = {
        "wall_s": round(time.perf_counter() - t_all, 2),
        "manifest_intact": bool(manifest["task0_manifest_intact"]),
        "exogenous_rng_order_invariant": bool(order_invariant_ok),
        "topo4_same_pickup_dropoff_audit": topo4_same_pu_do,
        "snapshot_leak_audit": {
            "n_snapshots": len(snap_pairs),
            "avg_unreleased_pending_stripped": round(sum(s["n_unreleased_pending"] for s in snap_pairs) / max(1, len(snap_pairs)), 2),
            "pct_episodes_with_hidden_intruders": round(100.0 * sum(1 for s in snap_pairs if s["n_visible_intruders"] < s["n_total_intruders"]) / max(1, len(snap_pairs)), 1),
            "action_agreement_causal_vs_clairvoyant": round(agree_c_clr, 4),
            "action_agreement_40s_vs_60s": round(agree_40_60, 4),
        },
        "overall_by_mode": overall,
        "causal_gain_vs_always_reroute_pct": causal_gain_pct,
        "clairvoyant_gain_vs_always_reroute_pct": clair_gain_pct,
        "paired_causal_vs_det": paired_causal_vs_det,
        "paired_clairvoyant_vs_det": paired_clair_vs_det,
        "paired_causal_vs_clairvoyant": paired_causal_vs_clair,
        "episodes": raw_clean,
    }
    (CARL_OUT_DIR / "crn_causal_integrity_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    md = [
        "# Task 1: Evidence Freeze & CRN Causal Integrity Report (`IF-CARL-DECISION-VALUE-01`)",
        "",
        f"> 总耗时: `{report['wall_s']:.2f} s` · Task 0 冻结指纹一致: **`{report['manifest_intact']}`** · 外生随机流独立不变量: **`{order_invariant_ok}`**",
        "",
        "## 一、已识别 Future-Leak 通道与剥离机制 (`metric_world.py` + `snapshot` 审计)",
        f"- 平均剥离未释放未来订单 (`pending` `release_s > t_s`): **`{report['snapshot_leak_audit']['avg_unreleased_pending_stripped']:.2f}` / 快照**",
        f"- 存在视线外/超距未感知障碍被剥离快照比例: **`{report['snapshot_leak_audit']['pct_episodes_with_hidden_intruders']:.1f}%`**",
        f"- 因果随机前瞻 vs 先知 CRN 动作一致率 (`H=40s`): **`{100*agree_c_clr:.1f}%`** | `40s` vs `60s` 动作一致率: **`{100*agree_40_60:.1f}%`** (`n={len(snap_pairs)}`)",
        f"- `topo4` `same_pickup_dropoff` 澄清: `narrow_spine` 实为 `{topo4_same_pu_do['narrow_spine_counts']}` / `{topo4_same_pu_do['total_tasks']}` 个起终点重合任务（`21/21` 系先期 `P4 cross_wing_yard` 同区段映射）。",
        "",
        "## 二、因果随机前瞻 (`Causal_Lookahead_M3_H40`) vs 先知参考 (`Clairvoyant_CRN_H40`) 闭环拆解",
        "| 策略模式 | 全样本完工率 | WaitRatio | StallS (s) | 单局耗时 (s) | 决策 P50 / P95 / P99 (ms) | ZeroCol |",
        "|---|---:|---:|---:|---:|---:|:---:|",
    ]
    for md_name in modes:
        o = overall[md_name]
        md.append(
            f"| `{md_name}` | **{100*o['comp_rate_mean']:.2f}%** | {o['wait_mean']:.4f} | {o['stalled_s_mean']:.1f} | "
            f"{o['ep_wall_s_mean']:.2f} | {o['lat_p50_ms']:.1f} / {o['lat_p95_ms']:.1f} / {o['lat_p99_ms']:.1f} | `{o['all_zero_col']}` |"
        )
    md.extend([
        "",
        "## 三、配对统计检验与真实因果空间结论",
        f"- **`Causal_Lookahead_M3_H40` vs `Always_REROUTE`**: 相对增益 **`{causal_gain_pct:+.2f}%`**, 配对差 `{paired_causal_vs_det['mean_diff']:+.4f}`, 95% CI `{paired_causal_vs_det['ci95']}`, Wilcoxon `p={paired_causal_vs_det['wilcoxon_p']:.5f}`",
        f"- **`Clairvoyant_CRN_H40` vs `Always_REROUTE`**: 相对增益 **`{clair_gain_pct:+.2f}%`**, 配对差 `{paired_clair_vs_det['mean_diff']:+.4f}`, 95% CI `{paired_clair_vs_det['ci95']}`, Wilcoxon `p={paired_clair_vs_det['wilcoxon_p']:.5f}`",
        f"- **`Causal` vs `Clairvoyant` 差值（先知信息溢价）**: `{paired_causal_vs_clair['mean_diff']:+.4f}`, 95% CI `{paired_causal_vs_clair['ci95']}`",
    ])
    (CARL_OUT_DIR / "crn_causal_integrity_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 1 report -> {CARL_OUT_DIR / 'crn_causal_integrity_report.md'}", flush=True)


if __name__ == "__main__":
    main()
