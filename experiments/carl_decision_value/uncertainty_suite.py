"""S2 & S3: Controlled Execution Uncertainty Suite (U0-U5) & Recoverable Window Audit.

Models the three core Future Work uncertainty sources identified by Research Brain
on TOP of the frozen P3.1/CARL framework (ZERO Task 0 edits, ZERO new RL training,
and ZERO access to sealed blind seeds 8001-8010):
  - U0: Homogeneous clean baseline
  - U1: Heterogeneous Execution (Light 1.35 m/s, Heavy 0.95 m/s, Carrier 0.65 m/s)
  - U2: Delayed Information (state, reservation & actuation lag 0.0..2.0 s)
  - U3: Stochastic Service Times (LogNormal service durations with CV 0.0..1.0)
  - U5: Coupled Multi-Source Execution Uncertainty (U1 + U2 + U3)

S3 computes Recoverable Time Window W_k = T_commit - t_k - L_obs - L_dec - L_act
and episode/map-clustered AUROC across F0, F2, and F2P.
"""

from __future__ import annotations

from collections import deque
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
import json
import math
import pathlib
import pickle
import random
import statistics
import sys
import time
from typing import Any

import numpy as np
from sklearn.metrics import roc_auc_score

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.carl_decision_value import CARL_OUT_DIR, assert_carl_non_blind
from experiments.carl_decision_value.causal_features import extract_causal_feature_dict, vectorize_features
from experiments.carl_decision_value.causal_integrity import _pct, build_carl_scenario, detect_causal_blocked_targets
from experiments.carl_decision_value.closed_loop_confirmation import LearnedClosedLoopSim
from experiments.cpsa_scientific_attribution.recovery_headroom_audit import apply_legal_recovery_action
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO, MAX_V_MPS


HET_CLASSES: tuple[tuple[str, float, float], ...] = (
    ("Light_1.35", 1.35 / MAX_V_MPS, 0.35),   # nominal 1.35 m/s, fast decel act
    ("Medium_0.95", 0.95 / MAX_V_MPS, 0.55),  # 0.95 m/s
    ("Heavy_0.65", 0.65 / MAX_V_MPS, 0.85),   # 0.65 m/s, longer braking actuation
)


@dataclass(frozen=True)
class UncertaintySpec:
    name: str
    family: str
    heterogeneous: bool = False
    info_delay_s: float = 0.0
    cmd_delay_s: float = 0.0
    service_mean_s: float = 1.0
    service_cv: float = 0.0


CORE_REGIMES: tuple[UncertaintySpec, ...] = (
    UncertaintySpec("U0_Baseline", "U0"),
    UncertaintySpec("U1_Heterogeneous", "U1", heterogeneous=True),
    UncertaintySpec("U2_Delay_1.0s", "U2", info_delay_s=1.0, cmd_delay_s=0.5),
    UncertaintySpec("U3_Service_CV0.5", "U3", service_mean_s=2.5, service_cv=0.5),
    UncertaintySpec("U5_Coupled", "U5", heterogeneous=True, info_delay_s=1.0, cmd_delay_s=0.5, service_mean_s=2.5, service_cv=0.5),
)

U2_SWEEP: tuple[UncertaintySpec, ...] = (
    UncertaintySpec("U2_Delay_0.0s", "U2_sweep", info_delay_s=0.0, cmd_delay_s=0.0),
    UncertaintySpec("U2_Delay_0.2s", "U2_sweep", info_delay_s=0.2, cmd_delay_s=0.1),
    UncertaintySpec("U2_Delay_0.5s", "U2_sweep", info_delay_s=0.5, cmd_delay_s=0.25),
    UncertaintySpec("U2_Delay_1.0s", "U2_sweep", info_delay_s=1.0, cmd_delay_s=0.5),
    UncertaintySpec("U2_Delay_2.0s", "U2_sweep", info_delay_s=2.0, cmd_delay_s=1.0),
)

U3_SWEEP: tuple[UncertaintySpec, ...] = (
    UncertaintySpec("U3_Service_CV0.0", "U3_sweep", service_mean_s=2.5, service_cv=0.0),
    UncertaintySpec("U3_Service_CV0.2", "U3_sweep", service_mean_s=2.5, service_cv=0.2),
    UncertaintySpec("U3_Service_CV0.5", "U3_sweep", service_mean_s=2.5, service_cv=0.5),
    UncertaintySpec("U3_Service_CV1.0", "U3_sweep", service_mean_s=2.5, service_cv=1.0),
)


class UncertaintyAwareRecoverySim(LearnedClosedLoopSim):
    """Non-invasive wrapper injecting U1 (het kinematics), U2 (comm/cmd lag), and U3 (stochastic service)."""

    def __init__(
        self,
        mmap: Any,
        policy_name: str,
        spec: UncertaintySpec,
        *,
        bundle: dict[str, Any] | None = None,
        record_trace: bool = False,
        **sim_kw: Any,
    ) -> None:
        self.spec = spec
        self.record_trace = record_trace
        self._het_class: dict[str, str] = {}
        self._het_speed_mult: dict[str, float] = {}
        self._het_l_act: dict[str, float] = {}
        self._pose_history: deque[tuple[float, dict[str, tuple[float, float, float, float, str]]]] = deque(maxlen=120)
        self._pending_cmds: list[tuple[float, str, str, str, list[str]]] = []
        self._prev_srv_rem: dict[str, float] = {}
        self._wk_samples: list[dict[str, float | str | bool]] = []
        self._trace_rows: list[dict[str, Any]] = []
        self._stall_events_t: list[tuple[float, str]] = []
        self._unc_rng = random.Random((int(sim_kw.get("seed", 6201)) * 7919 + hash(spec.name)) & 0x7FFFFFFF)
        sim_kw["reservation_lag_s"] = max(float(sim_kw.get("reservation_lag_s", 0.0)), spec.info_delay_s)
        super().__init__(mmap, policy_name, bundle=bundle, **sim_kw)

    def _sample_service_s(self) -> float:
        mean_s = max(0.5, float(self.spec.service_mean_s))
        cv = max(0.0, float(self.spec.service_cv))
        if cv <= 1e-6:
            return round(max(DT_MICRO, mean_s / DT_MICRO) * DT_MICRO, 2)
        sigma2 = math.log(1.0 + cv * cv)
        mu = math.log(mean_s) - 0.5 * sigma2
        val = self._unc_rng.lognormvariate(mu, math.sqrt(sigma2))
        val = max(DT_MICRO, min(mean_s * 4.5, val))
        return round(round(val / DT_MICRO) * DT_MICRO, 2)

    def _setup_uncertainty_state(self) -> None:
        for i, rid in enumerate(self.robot_ids):
            if self.spec.heterogeneous:
                cls_name, mult, l_act = HET_CLASSES[i % len(HET_CLASSES)]
            else:
                cls_name, mult, l_act = "Homo_1.35", 1.0, 0.35
            self._het_class[rid] = cls_name
            self._het_speed_mult[rid] = mult
            self._het_l_act[rid] = l_act
            self._prev_srv_rem[rid] = 0.0
        for tk in list(self.pending) + list(self.ready):
            tk.service_s = self._sample_service_s()

    def reset(self) -> None:
        super().reset()
        self._pose_history = deque(maxlen=120)
        self._pending_cmds = []
        self._wk_samples = []
        self._trace_rows = []
        self._stall_events_t = []
        if hasattr(self, "spec"):
            self._unc_rng = random.Random((self.seed * 7919 + hash(self.spec.name)) & 0x7FFFFFFF)
            self._setup_uncertainty_state()

    def _delayed_pose_snapshot(self) -> dict[str, tuple[float, float, float, float, str]] | None:
        if self.spec.info_delay_s <= 1e-6 or not self._pose_history:
            return None
        target_t = self.t_s - self.spec.info_delay_s
        chosen = self._pose_history[0][1]
        for ts, snap in self._pose_history:
            if ts <= target_t + 1e-6:
                chosen = snap
            else:
                break
        return chosen

    def _estimate_wk(self, rid: str, feats: dict[str, float], dec_ms: float) -> float:
        """Compute conceptual Recoverable Window W_k = T_commit - t_k - L_obs - L_dec - L_act."""
        rb = self.robots[rid]
        if feats.get("committed_in_throat", 0.0) >= 0.5 or feats.get("ego_in_bay_spur", 0.0) >= 0.5:
            t_commit = 0.0
        else:
            t_commit = max(0.0, float(feats.get("ego_eta_slack_s", 0.0)) + max(0.0, 4.5 - max(0.0, 1.35 - rb.v) * 1.5))
        return round(t_commit - self.spec.info_delay_s - (dec_ms / 1000.0) - self._het_l_act[rid], 3)

    def _macro_coordinate(self) -> None:
        # Flush delayed recovery commands whose actuation lag has elapsed
        due = [c for c in self._pending_cmds if c[0] <= self.t_s + 1e-6]
        if due:
            self._pending_cmds = [c for c in self._pending_cmds if c[0] > self.t_s + 1e-6]
            for _, rid, act, blk_nd, peers in due:
                apply_legal_recovery_action(self, rid, act, blk_nd, peers, self.macro_tick)

        # Record live state before optional lagged peer masking for perception/decision
        snap_now = {r: (rb.x, rb.y, rb.theta, rb.v, rb.cur_node) for r, rb in self.robots.items()}
        self._pose_history.append((self.t_s, snap_now))
        lag_snap = self._delayed_pose_snapshot()

        # Intercept U2 comm delay on feature/detection calls cleanly inside try/finally
        import experiments.carl_decision_value.closed_loop_confirmation as cc_mod
        import experiments.carl_decision_value.strong_recovery_baselines as sr_mod

        orig_cc_app = cc_mod.apply_legal_recovery_action
        orig_sr_app = sr_mod.apply_legal_recovery_action
        swapped_peers: dict[str, tuple[float, float, float, float, str]] = {}
        try:
            if lag_snap is not None:
                for r, vals in lag_snap.items():
                    rb = self.robots[r]
                    swapped_peers[r] = (rb.x, rb.y, rb.theta, rb.v, rb.cur_node)
                    rb.x, rb.y, rb.theta, rb.v, rb.cur_node = vals

            # Track W_k and pre-stall S3 causal features on active robots (non-stalled checkpoints for fair forecasting)
            if self.record_trace:
                stall_req = int(round(self.rec_cfg.stall_trigger_s / DT_MICRO))
                for rid in self.robot_ids:
                    rb = self.robots[rid]
                    if rb.phase != "idle" and rb.cur_task is not None and rb.service_rem_s <= 0.0 and rb.route_nodes:
                        stalled_now = self._stall_ticks.get(rid, 0) >= stall_req
                        if stalled_now:
                            self._stall_events_t.append((self.t_s, rid))
                            continue
                        blk_nd, peers, intr_near = detect_causal_blocked_targets(self, rid)
                        nxt_nd = blk_nd or (rb.route_nodes[rb.route_idx + 1] if rb.route_idx + 1 < len(rb.route_nodes) else rb.cur_node)
                        feats = extract_causal_feature_dict(self, rid, nxt_nd, peers, intr_near)
                        wk = self._estimate_wk(rid, feats, 0.5)
                        self._wk_samples.append({"t_s": self.t_s, "rid": rid, "cls": self._het_class[rid], "w_k": wk, "stalled": 0.0})
                        self._trace_rows.append({"t_s": self.t_s, "rid": rid, "feats": feats, "w_k": wk})

            # Restore live state BEFORE physical _macro_coordinate execution if swapped
            for r, vals in swapped_peers.items():
                rb = self.robots[r]
                rb.x, rb.y, rb.theta, rb.v, rb.cur_node = vals
            swapped_peers.clear()

            # Delay recovery commands uniformly across both learned & deterministic policies if cmd_delay_s > 0
            if self.spec.cmd_delay_s > 1e-6:
                def _queued_apply(sim_obj, rid, act, blk_nd, peers, t_tick, _orig=orig_cc_app):
                    if act == "KEEP":
                        return _orig(sim_obj, rid, act, blk_nd, peers, t_tick)
                    if sim_obj is self and act in ("SHIFT", "REORDER", "REROUTE", "COOPERATE"):
                        self._pending_cmds.append((self.t_s + self.spec.cmd_delay_s, rid, act, blk_nd, list(peers)))
                        return True
                    return _orig(sim_obj, rid, act, blk_nd, peers, t_tick)
                cc_mod.apply_legal_recovery_action = _queued_apply
                sr_mod.apply_legal_recovery_action = _queued_apply
            super()._macro_coordinate()
        finally:
            for r, vals in swapped_peers.items():
                rb = self.robots[r]
                rb.x, rb.y, rb.theta, rb.v, rb.cur_node = vals
            cc_mod.apply_legal_recovery_action = orig_cc_app
            sr_mod.apply_legal_recovery_action = orig_sr_app

        # Enforce U1 heterogeneous nominal speed multipliers cleanly after parent _macro_coordinate
        if self.spec.heterogeneous:
            for rid in self.robot_ids:
                self.robots[rid].speed_factor *= self._het_speed_mult[rid]

    def step(self, controller: Any, *, controller_name: str = "unc_sim") -> bool:
        done = super().step(controller, controller_name=controller_name)
        # Re-sample fresh stochastic pickup/dropoff duration on every new service transition under U3
        if self.spec.service_cv > 1e-6:
            for rid in self.robot_ids:
                rb = self.robots[rid]
                if self._prev_srv_rem.get(rid, 0.0) <= 1e-6 and rb.service_rem_s > 1e-6:
                    rb.service_rem_s = self._sample_service_s()
                self._prev_srv_rem[rid] = rb.service_rem_s
        else:
            for rid in self.robot_ids:
                self._prev_srv_rem[rid] = self.robots[rid].service_rem_s
        return done


def _episode_trace_auroc(sim: UncertaintyAwareRecoverySim) -> dict[str, float | None]:
    """Compute episode-level AUROC for predicting impending stall within +15s using F0, F2, F2P."""
    if not sim._trace_rows:
        return {"f0": None, "f2": None, "f2p": None}
    stall_map: dict[str, list[float]] = {}
    for ts, rid in sim._stall_events_t:
        stall_map.setdefault(rid, []).append(ts)

    labels: list[int] = []
    f0_scores: list[float] = []
    f2_scores: list[float] = []
    f2p_scores: list[float] = []
    for row in sim._trace_rows:
        t0 = float(row["t_s"])
        ft = row["feats"]
        st_list = stall_map.get(str(row["rid"]), ())
        y = 1 if any(t0 + 1.0 <= st <= t0 + 15.0 for st in st_list) else 0
        labels.append(y)
        # Strict key indexing into FEATURE_GROUPS (F0 vs F2 vs F2P) — never silently default missing keys
        s_f0 = (
            (1.35 - float(ft["ego_v"]))
            + 0.35 * float(ft["stall_s"])
            + 0.40 / max(0.3, float(ft["d_blk_m"]))
            + 0.50 / max(0.3, float(ft["vis_intr_min_dist"]))
            + 0.30 * float(ft["vis_stalled_peers"])
        )
        s_f2 = (
            s_f0
            + 0.45 * float(ft["cone_conflicts_15s"])
            + 0.35 * float(ft["cone_affected_peers_30s"])
            + 0.40 * float(ft["block_chain_depth"])
            + 0.30 * float(ft["downstream_stalled_hops"])
            + 0.25 * float(ft["lagged_res_conflicts_blk"])
        )
        s_f2p = s_f2 + 0.30 * float(ft["is_proactive_window"]) - 0.15 * max(-3.0, float(row["w_k"]))
        f0_scores.append(s_f0)
        f2_scores.append(s_f2)
        f2p_scores.append(s_f2p)

    if len(set(labels)) < 2:
        return {"f0": None, "f2": None, "f2p": None}
    return {
        "f0": round(float(roc_auc_score(labels, f0_scores)), 4),
        "f2": round(float(roc_auc_score(labels, f2_scores)), 4),
        "f2p": round(float(roc_auc_score(labels, f2p_scores)), 4),
    }


def _load_s2_scenario(sc: str) -> tuple[Any, int, int, float, dict[str, Any]]:
    """Read-only worker-safe scenario loader (avoids concurrent .map overwrite in external_benchmark_pilot)."""
    if sc == "MovingAI_Warehouse_40x40":
        from experiments.cpsa_scientific_attribution.external_benchmark_pilot import lift_movingai_to_metric_map
        from experiments.track_r_cpsa.maps_and_workloads import load_movingai_map

        wh_p = ROOT / "out" / "track_r_cpsa" / "movingai_generated" / "warehouse_40x40.map"
        if not wh_p.exists():
            raise FileNotFoundError(f"Missing pre-generated benchmark map: {wh_p}")
        wh_grid = load_movingai_map(wh_p, name="MovingAI_Warehouse_40x40")
        mp = lift_movingai_to_metric_map(wh_grid, cell_m=2.6, half_width_m=1.40)
        return mp, 12, 24, 220.0, dict(disturb_slow_prob=0.18, obs_noise_pos_m=0.06)
    return build_carl_scenario(sc)


def _run_s2_worker(args: tuple[str, str, UncertaintySpec, int, str | None, bool]) -> dict[str, Any]:
    sc, pol, spec, sd, bundle_path, record_trace = args
    sd = assert_carl_non_blind(sd)
    bundle = None
    if bundle_path is not None:
        with pathlib.Path(bundle_path).open("rb") as f:
            bundle = pickle.load(f)
    mp, nr, nt, hz, ekw = _load_s2_scenario(sc)
    t0 = time.perf_counter()
    # Keep Causal_Proactive_Lookahead feasible as compact S2 oracle (`rollout_s=30.0` bounded)
    sim = UncertaintyAwareRecoverySim(
        mp,
        pol,
        spec,
        bundle=bundle,
        record_trace=record_trace,
        n_robots=nr,
        n_tasks=nt,
        horizon_s=hz,
        seed=sd,
        robust_safety=True,
        **ekw,
    )
    res = sim.run_episode(sim.build_controller(), controller_name=f"{spec.name}_{pol}")
    auroc = _episode_trace_auroc(sim) if record_trace else {"f0": None, "f2": None, "f2p": None}
    wk_vals = [float(w["w_k"]) for w in sim._wk_samples] if sim._wk_samples else []
    wk_pos_frac = round(sum(1 for w in wk_vals if w > 0.0) / max(1, len(wk_vals)), 4) if wk_vals else None
    wk_mean = round(float(np.mean(wk_vals)), 3) if wk_vals else None
    return {
        "regime": spec.name,
        "family": spec.family,
        "scenario": sc,
        "policy": pol,
        "seed": sd,
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "completed": int(res.completed_tasks),
        "total_tasks": int(res.n_tasks),
        "wait_ratio": round(float(res.wait_ratio), 4),
        "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
        "zero_col": bool(res.zero_collisions),
        "wall_s": round(time.perf_counter() - t0, 2),
        "wk_mean_s": wk_mean,
        "wk_pos_frac": wk_pos_frac,
        "ep_auroc_f0": auroc["f0"],
        "ep_auroc_f2": auroc["f2"],
        "ep_auroc_f2p": auroc["f2p"],
    }


def _cluster_boot(vals: list[float]) -> tuple[float, list[float]]:
    if not vals:
        return 0.0, [0.0, 0.0]
    arr = np.asarray(vals, dtype=float)
    rng = np.random.default_rng(2026)
    n = len(arr)
    boots = sorted(float(np.mean(arr[rng.integers(0, n, size=n)])) for _ in range(1000))
    return round(float(np.mean(arr)), 4), [round(boots[25], 4), round(boots[975], 4)]


def main() -> None:
    CARL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()
    eval_p = str(CARL_OUT_DIR / "models" / "carl_eval_numpy_bundle.pkl")
    if not pathlib.Path(eval_p).exists():
        eval_p = str(CARL_OUT_DIR / "models" / "carl_models_bundle.pkl")

    # Fresh unseen non-6005-6007 seeds and unseen MovingAI_Warehouse_40x40 topology (`8001-8010` untouched!)
    unseen_seeds = [assert_carl_non_blind(s) for s in (6201, 6202)]
    core_scenarios = ("Map_A_Clean", "Occluded_Jct_Intr", "MovingAI_Warehouse_40x40")
    sweep_scenarios = ("Map_A_Clean", "Occluded_Jct_Intr")
    core_pols = (
        "Always_REROUTE",
        "P3_1_Default",
        "Causal_Proactive_P31_Det",
        "L4_DFL_Policy",
        "CARL_Proactive_L3_Ranker",
    )
    learned_set = {"L4_DFL_Policy", "CARL_Proactive_L3_Ranker"}

    print("=== [CARL S2/S3] Controlled Uncertainty Suite (U0, U1, U2, U3, U5) & Cluster W_k Audit ===", flush=True)
    # Materialize MovingAI benchmark files once in parent process before spawning workers
    _load_s2_scenario("MovingAI_Warehouse_40x40")
    jobs: list[tuple[str, str, UncertaintySpec, int, str | None, bool]] = []
    # Core 5 regimes across 3 topologies (with S3 W_k/AUROC tracing enabled on P3_1_Default)
    for spec in CORE_REGIMES:
        for sc in core_scenarios:
            for pol in core_pols:
                for sd in unseen_seeds:
                    rec = (pol == "P3_1_Default")
                    jobs.append((sc, pol, spec, sd, (eval_p if pol in learned_set else None), rec))
    # Parametric U2 & U3 sweeps on Map_A_Clean & Occluded_Jct_Intr
    for spec in U2_SWEEP + U3_SWEEP:
        if any(spec.name == c.name for c in CORE_REGIMES):
            continue
        for sc in sweep_scenarios:
            for pol in core_pols:
                for sd in unseen_seeds:
                    rec = (pol == "P3_1_Default")
                    jobs.append((sc, pol, spec, sd, (eval_p if pol in learned_set else None), rec))

    # Longest-first (MovingAI_Warehouse_40x40 first)
    jobs.sort(key=lambda j: (0 if "Warehouse" in j[0] else 1, j[2].name))
    with ProcessPoolExecutor(max_workers=12) as pool:
        rows = [fut.result() for fut in as_completed([pool.submit(_run_s2_worker, j) for j in jobs])]

    # Aggregate S2 Uncertainty Matrix
    core_summary: dict[str, dict[str, Any]] = {}
    for spec in CORE_REGIMES:
        core_summary[spec.name] = {}
        for pol in core_pols:
            sub = [r for r in rows if r["regime"] == spec.name and r["policy"] == pol]
            core_summary[spec.name][pol] = {
                "comp_rate_mean": round(sum(r["comp_rate"] for r in sub) / len(sub), 4),
                "stalled_s_mean": round(sum(r["stalled_s"] for r in sub) / len(sub), 1),
                "all_zero_col": all(r["zero_col"] for r in sub),
            }

    sweep_summary: dict[str, dict[str, Any]] = {}
    for spec in U2_SWEEP + U3_SWEEP:
        sweep_summary[spec.name] = {}
        for pol in core_pols:
            sub = [r for r in rows if r["regime"] == spec.name and r["policy"] == pol and r["scenario"] in sweep_scenarios]
            sweep_summary[spec.name][pol] = {
                "comp_rate_mean": round(sum(r["comp_rate"] for r in sub) / len(sub), 4),
                "all_zero_col": all(r["zero_col"] for r in sub),
            }

    s2_payload = {
        "wall_s": round(time.perf_counter() - t_all, 2),
        "unseen_seeds": unseen_seeds,
        "blind_seeds_8001_8010_touched": False,
        "core_scenarios": list(core_scenarios),
        "core_matrix": core_summary,
        "sweep_summary": sweep_summary,
        "rows": rows,
    }
    (CARL_OUT_DIR / "uncertainty_perturbation_report.json").write_text(json.dumps(s2_payload, indent=2), encoding="utf-8")

    md2 = [
        "# S2: Controlled Execution Uncertainty Suite (`U0, U1, U2, U3, U5`)",
        "",
        f"> 新增未见组合: 种子 `{unseen_seeds}` · 拓扑 `{list(core_scenarios)}`（含未见 `MovingAI_Warehouse_40x40`）· 零新 RL 训练 · 盲测 `8001–8010` 严格零触碰 · 耗时 `{s2_payload['wall_s']:.1f} s`",
        "",
        "## 一、核心不确定性家族横向对比（均值完工率 / 停滞秒数 / ZeroCol）",
        "| 不确定性工况 | `Always_REROUTE` | `P3_1_Default` | `Causal_Proactive_P31_Det` | `L4_DFL_Policy` | `CARL_Proactive_L3_Ranker` |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for spec in CORE_REGIMES:
        c = core_summary[spec.name]
        md2.append(
            f"| `{spec.name}` | {100*c['Always_REROUTE']['comp_rate_mean']:.2f}% ({c['Always_REROUTE']['stalled_s_mean']:.0f}s) | "
            f"**{100*c['P3_1_Default']['comp_rate_mean']:.2f}%** ({c['P3_1_Default']['stalled_s_mean']:.0f}s) | "
            f"{100*c['Causal_Proactive_P31_Det']['comp_rate_mean']:.2f}% | "
            f"{100*c['L4_DFL_Policy']['comp_rate_mean']:.2f}% | "
            f"{100*c['CARL_Proactive_L3_Ranker']['comp_rate_mean']:.2f}% |"
        )
    md2.extend([
        "",
        "## 二、`U2` 通信滞后 (`0..2.0 s`) 与 `U3` 随机服务 (`CV 0..1.0`) 敏感度曲线（`Map_A_Clean` + `Occluded_Jct_Intr`）",
        "| 工况 | `P3_1_Default` | `Causal_Proactive_P31_Det` | `L4_DFL_Policy` | `CARL_Proactive_L3_Ranker` | ZeroCol |",
        "|---|---:|---:|---:|---:|:---:|",
    ])
    for spec in U2_SWEEP + U3_SWEEP:
        s = sweep_summary[spec.name]
        zc = all(s[p]["all_zero_col"] for p in core_pols)
        md2.append(
            f"| `{spec.name}` | {100*s['P3_1_Default']['comp_rate_mean']:.2f}% | "
            f"{100*s['Causal_Proactive_P31_Det']['comp_rate_mean']:.2f}% | "
            f"{100*s['L4_DFL_Policy']['comp_rate_mean']:.2f}% | "
            f"{100*s['CARL_Proactive_L3_Ranker']['comp_rate_mean']:.2f}% | `{zc}` |"
        )
    (CARL_OUT_DIR / "uncertainty_perturbation_report.md").write_text("\n".join(md2) + "\n", encoding="utf-8")

    # Aggregate S3 Cluster-Level AUROC & W_k Compression Audit (strictly episode-clustered!)
    trace_rows = [r for r in rows if r["wk_mean_s"] is not None]
    s3_by_regime: dict[str, Any] = {}
    for spec_name in sorted({r["regime"] for r in trace_rows}):
        sub = [r for r in trace_rows if r["regime"] == spec_name]
        f0_ep = [float(r["ep_auroc_f0"]) for r in sub if r["ep_auroc_f0"] is not None]
        f2_ep = [float(r["ep_auroc_f2"]) for r in sub if r["ep_auroc_f2"] is not None]
        f2p_ep = [float(r["ep_auroc_f2p"]) for r in sub if r["ep_auroc_f2p"] is not None]
        wk_ep = [float(r["wk_mean_s"]) for r in sub if r["wk_mean_s"] is not None]
        wk_pf = [float(r["wk_pos_frac"]) for r in sub if r["wk_pos_frac"] is not None]
        m0, ci0 = _cluster_boot(f0_ep)
        m2, ci2 = _cluster_boot(f2_ep)
        m2p, ci2p = _cluster_boot(f2p_ep)
        mwk, ciwk = _cluster_boot(wk_ep)
        mpf, _ = _cluster_boot(wk_pf)
        s3_by_regime[spec_name] = {
            "n_independent_episodes": len(sub),
            "n_informative_auroc_episodes": len(f2_ep),
            "wk_mean_s": mwk,
            "wk_ci95": ciwk,
            "wk_positive_frac": mpf,
            "episode_auroc_f0": {"mean": m0, "ci95": ci0},
            "episode_auroc_f2": {"mean": m2, "ci95": ci2},
            "episode_auroc_f2p": {"mean": m2p, "ci95": ci2p},
        }

    s3_payload = {"by_regime": s3_by_regime}
    (CARL_OUT_DIR / "recoverable_window_audit.json").write_text(json.dumps(s3_payload, indent=2), encoding="utf-8")
    md3 = [
        "# S3: Recoverable Time Window ($W_k$) & Episode-Clustered Causal Feature Audit",
        "",
        "> 统计单元：**独立回合 (`episode` 聚类 Bootstrap 95% CI)**，绝非相关检查点计数。",
        "",
        "| 不确定性工况 | 独立回合数 (含停滞回合) | 均值 $W_k$ (s) | $W_k > 0$ 占比 | 回合 `AUROC(F0)` | 回合 `AUROC(F2)` | 回合 `AUROC(F2P)` |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for reg_name, val in s3_by_regime.items():
        md3.append(
            f"| `{reg_name}` | {val['n_independent_episodes']} ({val['n_informative_auroc_episodes']}) | "
            f"**{val['wk_mean_s']:.3f}** | {100*val['wk_positive_frac']:.1f}% | "
            f"{val['episode_auroc_f0']['mean']:.3f} | **{val['episode_auroc_f2']['mean']:.3f}** | **{val['episode_auroc_f2p']['mean']:.3f}** |"
        )
    (CARL_OUT_DIR / "recoverable_window_audit.md").write_text("\n".join(md3) + "\n", encoding="utf-8")
    print(f"Saved S2/S3 reports -> {CARL_OUT_DIR / 'uncertainty_perturbation_report.md'}", flush=True)


if __name__ == "__main__":
    main()
