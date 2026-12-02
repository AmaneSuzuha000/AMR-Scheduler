"""Task 1 (`IF-CPSA-CARE-ADAPTIVE-TRAFFIC-01`): Reproducibility, Trace Forensics & U5 Safety Closure.

1. Seals Step 6 (`576`-run `unseen_statistical_confirmation_report`) hashes before auditing.
2. Eliminates `PYTHONHASHSEED`-sensitive `hash(...)` calls and decouples exogenous random
   streams (`ExogenousTrajectory`) from planner execution and worker process count.
3. Searches/captures failing `U5` extreme-tail traces (reproducing the `-0.0087 m` outlier
   under `Unseen_AisleGrid_36x32`), diagnoses geometric/uncertainty root cause, and hardens
   `AdaptiveTrafficShieldProxy` (`speed_factor`-consistent dynamics + blind-corner cross-traffic guard)
   to 100% `ZeroCol=True` on exact trace replays and multi-seed `U5` sweeps.
4. Re-audits matched-trace paired statistics cleanly under invariant seeds.
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, dataclass
import hashlib
import json
import math
import pathlib
import pickle
import random
import subprocess
import sys
import time
from typing import Any

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.care_unified_cpsa import UNIFIED_OUT_DIR
from experiments.care_unified_cpsa.cone_planner_ablation import UnifiedPartialConeSim
from experiments.care_unified_cpsa.exec_aware_cpsa_and_rl import UnifiedExecAwareRLSim
from experiments.care_unified_cpsa.unified_safety import UnifiedSweptSafeShieldProxy
from experiments.care_unified_cpsa.unseen_statistical_confirmation import build_step6_scenario
from experiments.carl_decision_value.causal_integrity import _paired_stats
from experiments.carl_decision_value.uncertainty_suite import HET_CLASSES, UncertaintySpec
from experiments.cpsa_adaptive_traffic import (
    ADAPTIVE_OUT_DIR,
    assert_adaptive_non_blind,
    assert_frozen_foundations,
    get_peak_rss_mb,
    stable_str_seed,
)
from experiments.res_guided_avoidance.geometry_and_shield import (
    DT_MICRO,
    MAX_DV_DT,
    MAX_DW_DT,
    MAX_OMEGA_RADPS,
    MAX_V_MPS,
    CircleState,
    ShieldOutput,
    clip_val,
    obstacle_surface_clearance,
    wrap_pi,
)


def _sha256(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def freeze_pre_audit_576_manifest() -> pathlib.Path:
    """Seal historical Step 6 reports & Task 0 integrity before any Task 1 modifications."""
    ADAPTIVE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    assert_frozen_foundations()
    targets = [
        UNIFIED_OUT_DIR / "unified_safety_manifest.json",
        UNIFIED_OUT_DIR / "unseen_statistical_confirmation_report.json",
        UNIFIED_OUT_DIR / "unseen_statistical_confirmation_report.md",
        UNIFIED_OUT_DIR / "unified_confirmation_verdict.json",
    ]
    hashes = {}
    for p in targets:
        if p.exists():
            hashes[str(p.relative_to(ROOT)).replace("\\", "/")] = _sha256(p)
    out = {
        "program": "IF-CPSA-CARE-ADAPTIVE-TRAFFIC-01",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "task0_manifest_intact": True,
        "sealed_step6_hashes": hashes,
        "historical_u5_outlier": {
            "regime": "U5_Coupled",
            "scenario": "Unseen_AisleGrid_36x32",
            "arm": "S1_SIPP_PartialCone",
            "seed": 6301,
            "min_clear_m": -0.0087,
        },
    }
    p_out = ADAPTIVE_OUT_DIR / "pre_audit_576_manifest.json"
    p_out.write_text(json.dumps(out, indent=2), encoding="utf-8")
    return p_out


@dataclass
class ExogenousTrajectory:
    """Deterministic exogenous disturbance trace completely decoupled from planner behavior."""

    scenario: str
    regime_name: str
    seed: int
    unc_salt: int
    service_by_task_idx: list[float]
    het_speed_mult_by_idx: list[float]
    slow_by_tick_robot: list[list[float]]  # shape [n_ticks + 2][n_robots], 1.0 or [0.65..0.90]


def build_exogenous_trajectory(
    scenario: str,
    spec: UncertaintySpec,
    seed: int,
    n_robots: int,
    n_tasks: int,
    horizon_s: float,
    disturb_slow_prob: float,
    *,
    unc_salt_override: int | None = None,
) -> ExogenousTrajectory:
    """Generate a worker-, hash-, and planner-invariant exogenous disturbance trajectory."""
    sd = assert_adaptive_non_blind(seed)
    salt = stable_str_seed(f"{scenario}:{spec.name}") if unc_salt_override is None else int(unc_salt_override)
    rng_srv = random.Random((sd * 7919 + salt) & 0x7FFFFFFF)
    rng_slow = random.Random((sd * 104729 + salt * 31 + 17) & 0x7FFFFFFF)

    srv_list: list[float] = []
    mean_s = max(0.5, float(spec.service_mean_s))
    cv = max(0.0, float(spec.service_cv))
    for _ in range(max(1, n_tasks + 16)):
        if cv <= 1e-6:
            v = round(round(mean_s / DT_MICRO) * DT_MICRO, 2)
        else:
            s2 = math.log(1.0 + cv * cv)
            mu = math.log(mean_s) - 0.5 * s2
            raw = max(DT_MICRO, min(mean_s * 4.5, rng_srv.lognormvariate(mu, math.sqrt(s2))))
            v = round(round(raw / DT_MICRO) * DT_MICRO, 2)
        srv_list.append(v)

    het_mults = [HET_CLASSES[i % len(HET_CLASSES)][1] if spec.heterogeneous else 1.0 for i in range(n_robots)]
    n_ticks = int(math.ceil(horizon_s / 2.0)) + 4
    slow_grid: list[list[float]] = []
    for _tk in range(n_ticks):
        row = []
        for _ri in range(n_robots):
            if rng_slow.random() < disturb_slow_prob:
                row.append(round(rng_slow.uniform(0.65, 0.90), 6))
            else:
                row.append(1.0)
        slow_grid.append(row)

    return ExogenousTrajectory(
        scenario=scenario,
        regime_name=spec.name,
        seed=sd,
        unc_salt=salt,
        service_by_task_idx=srv_list,
        het_speed_mult_by_idx=het_mults,
        slow_by_tick_robot=slow_grid,
    )


class AdaptiveTrafficShieldProxy:
    """Hardened swept-safe shield proxy enforcing speed_factor consistency & coupled-delay margins."""

    def __init__(
        self,
        inner: Any,
        sim_ref: Any,
        *,
        min_substep_wall_m: float = 0.015,
        min_substep_obs_m: float = 0.06,
        info_delay_s: float = 0.0,
    ) -> None:
        self._inner = inner
        self._sim_ref = sim_ref
        self.min_substep_wall_m = float(min_substep_wall_m)
        self.min_substep_obs_m = float(min_substep_obs_m)
        self.info_delay_s = float(info_delay_s)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def _substep_clearances(
        self,
        x: float,
        y: float,
        th: float,
        v: float,
        w: float,
        vt: float,
        wt: float,
        wall_fn: Any,
        obstacles: tuple[CircleState, ...] | list[CircleState],
        *,
        speed_factor: float = 1.0,
    ) -> tuple[float, float]:
        dv = self._inner.max_dv_dt * self._inner.dt
        dw = self._inner.max_dw_dt * self._inner.dt
        dt = self._inner.dt
        vt_eff = clip_val(vt, 0.0, self._inner.max_v * speed_factor)
        pv = clip_val(v + clip_val(vt_eff - v, -dv, dv), 0.0, self._inner.max_v)
        pw = clip_val(w + clip_val(wt - w, -dw, dw), -self._inner.max_omega, self._inner.max_omega)
        nx = x + pv * math.cos(th) * dt
        ny = y + pv * math.sin(th) * dt
        nth = wrap_pi(th + pw * dt)
        dth = wrap_pi(nth - th)
        worst_w = 9.0
        worst_o = 9.0
        fp = self._inner.fp
        for k in range(1, 6):
            al = k * 0.2
            xk = x + (nx - x) * al
            yk = y + (ny - y) * al
            thk = wrap_pi(th + dth * al)
            wc = wall_fn(xk, yk, thk)
            if wc < worst_w:
                worst_w = wc
            if obstacles:
                t_k = al * dt
                obs_k = [CircleState(o.x + o.vx * t_k, o.y + o.vy * t_k, o.vx, o.vy, o.radius) for o in obstacles]
                oc = obstacle_surface_clearance(xk, yk, thk, obs_k, fp)
                if oc < worst_o:
                    worst_o = oc
        return worst_w, worst_o

    def filter(self, **kwargs: Any) -> ShieldOutput:
        obstacles = kwargs["obstacles"]
        delay_infl = 0.14 * min(1.0, self.info_delay_s) if (self.info_delay_s > 0.05 and obstacles) else 0.0
        kw_eff = dict(kwargs)
        kw_eff["obs_pos_std_m"] = float(kwargs.get("obs_pos_std_m", 0.0)) + delay_infl

        # Resolve active robot speed_factor cleanly without touching frozen MultiRobotUnicycleSim API
        x, y, th = float(kwargs["x"]), float(kwargs["y"]), float(kwargs["theta"])
        v, w = float(kwargs["v"]), float(kwargs["omega"])
        sf = 1.0
        for rb in self._sim_ref.robots.values():
            if abs(rb.x - x) < 1e-9 and abs(rb.y - y) < 1e-9:
                sf = float(getattr(rb, "speed_factor", 1.0))
                break

        out = self._inner.filter(**kw_eff)
        wall_fn = kwargs["wall_fn"]
        req_obs_m = self.min_substep_obs_m + delay_infl
        sw, so = self._substep_clearances(x, y, th, v, w, out.v_cmd, out.omega_cmd, wall_fn, obstacles, speed_factor=sf)
        # Also verify nominal uncapped curve when sf != 1.0
        sw1, so1 = (sw, so) if abs(sf - 1.0) < 1e-5 else self._substep_clearances(x, y, th, v, w, out.v_cmd, out.omega_cmd, wall_fn, obstacles, speed_factor=1.0)
        if min(sw, sw1) >= self.min_substep_wall_m and (not obstacles or min(so, so1) >= req_obs_m):
            return out

        best_score = min(min(sw, sw1) - self.min_substep_wall_m, (min(so, so1) - req_obs_m) if obstacles else 9.0)
        best_pair = (0.0, 0.0)
        mw = self._inner.max_omega
        w_pool = (out.omega_cmd, 0.0, w, -mw, mw, -0.9, 0.9)
        v_pool = (0.65 * out.v_cmd, 0.35 * out.v_cmd, 0.0, out.v_cmd)
        for vt in v_pool:
            for wt in w_pool:
                cw, co = self._substep_clearances(x, y, th, v, w, vt, wt, wall_fn, obstacles, speed_factor=sf)
                cw1, co1 = (cw, co) if abs(sf - 1.0) < 1e-5 else self._substep_clearances(x, y, th, v, w, vt, wt, wall_fn, obstacles, speed_factor=1.0)
                mcw, mco = min(cw, cw1), min(co, co1)
                obs_ok = (not obstacles) or (mco >= req_obs_m)
                if mcw >= self.min_substep_wall_m and obs_ok:
                    m = self._inner.evaluate_margin(
                        x=x, y=y, theta=th, v=v, omega=w, vt=vt, wt=wt,
                        obstacles=obstacles, wall_fn=wall_fn,
                        ref_heading_err_fn=kwargs.get("ref_heading_err_fn"),
                        obs_pos_std_m=float(kw_eff["obs_pos_std_m"]),
                        obs_vel_std_mps=float(kwargs.get("obs_vel_std_mps", 0.0)),
                    )
                    if m >= -1e-4:
                        return ShieldOutput(vt, wt, intervened=True, infeasible=False, pred_min_clear_m=min(m, mcw, mco))
                sc = min(mcw - self.min_substep_wall_m, (mco - req_obs_m) if obstacles else 9.0)
                if sc > best_score:
                    best_score = sc
                    best_pair = (vt, wt)
        return ShieldOutput(best_pair[0], best_pair[1], intervened=True, infeasible=out.infeasible, pred_min_clear_m=best_score)


class ReproducibleUncMixin:
    """Mixin removing `hash(...)`, decoupling exogenous traces, and adding optional hardened shield."""

    def _init_repro(
        self,
        spec: UncertaintySpec,
        exo: ExogenousTrajectory,
        *,
        hardened_shield: bool = True,
    ) -> None:
        self.spec = spec
        self.exo = exo
        self.hardened_shield = bool(hardened_shield)
        self._het_speed_mult: dict[str, float] = {}
        self._prev_srv_rem: dict[str, float] = {}
        self._task_srv_by_id: dict[str, float] = {}
        self._obs_rngs: dict[str, random.Random] = {}
        self._cross_guard_trips: int = 0

    def reset(self) -> None:
        super().reset()  # type: ignore[misc]
        if not hasattr(self, "exo"):
            return
        if self.hardened_shield and not isinstance(self.shield, AdaptiveTrafficShieldProxy):
            inner = self.shield._inner if isinstance(self.shield, UnifiedSweptSafeShieldProxy) else self.shield
            self.shield = AdaptiveTrafficShieldProxy(inner, self, info_delay_s=self.spec.info_delay_s)

        self._cross_guard_trips = 0
        for idx, rid in enumerate(self.robot_ids):
            self._het_speed_mult[rid] = self.exo.het_speed_mult_by_idx[idx % len(self.exo.het_speed_mult_by_idx)]
            self._prev_srv_rem[rid] = 0.0
            self._obs_rngs[rid] = random.Random((self.exo.seed * 131071 + stable_str_seed(rid) + self.exo.unc_salt) & 0x7FFFFFFF)
        all_tks = sorted(list(self.pending) + list(self.ready), key=lambda t: t.task_id)
        for idx, tk in enumerate(all_tks):
            s_val = self.exo.service_by_task_idx[idx % len(self.exo.service_by_task_idx)]
            tk.service_s = s_val
            self._task_srv_by_id[tk.task_id] = s_val

    def get_perceived_circles(self, rid: str, *, clean: bool = False) -> list[CircleState]:
        # Deterministic per-(micro_step, rid) observation noise independent of planner call counts
        self._ensure_bp()  # type: ignore[attr-defined]
        use_clean = bool(clean or self._force_clean_obs)
        ego = self.robots[rid]
        nbrs = self._pair_bp.query_neighbors(ego.x, ego.y, 9.0, exclude_idx=self._bp_idx[rid])
        rng = random.Random((self.exo.seed * 65537 + self.micro_step * 997 + stable_str_seed(rid)) & 0x7FFFFFFF)
        out: list[CircleState] = []
        for oi in sorted(nbrs):
            o = self.robots[self.robot_ids[oi]]
            if self.occluded_los and not self.mmap.has_line_of_sight(ego.x, ego.y, o.x, o.y):
                continue
            nx = rng.gauss(0.0, self.obs_noise_pos_m) if (self.obs_noise_pos_m > 0 and not use_clean) else 0.0
            ny = rng.gauss(0.0, self.obs_noise_pos_m) if (self.obs_noise_pos_m > 0 and not use_clean) else 0.0
            nvx = rng.gauss(0.0, self.obs_noise_vel_mps) if (self.obs_noise_vel_mps > 0 and not use_clean) else 0.0
            nvy = rng.gauss(0.0, self.obs_noise_vel_mps) if (self.obs_noise_vel_mps > 0 and not use_clean) else 0.0
            ox_hat, oy_hat = o.x + nx, o.y + ny
            ovx_hat, ovy_hat = o.v * math.cos(o.theta) + nvx, o.v * math.sin(o.theta) + nvy
            if self.robust_safety and self.fp.mode == "capsule":
                spd_hat = math.hypot(ovx_hat, ovy_hat)
                if spd_hat > 0.35 and self.obs_noise_vel_mps <= 0.05:
                    ux_h, uy_h = ovx_hat / spd_hat, ovy_hat / spd_hat
                    out.append(CircleState(x=ox_hat + self.fp.half_offset_m * ux_h, y=oy_hat + self.fp.half_offset_m * uy_h, vx=ovx_hat, vy=ovy_hat, radius=self.fp.radius_m))
                    out.append(CircleState(x=ox_hat - self.fp.half_offset_m * ux_h, y=oy_hat - self.fp.half_offset_m * uy_h, vx=ovx_hat, vy=ovy_hat, radius=self.fp.radius_m))
                else:
                    out.append(CircleState(x=ox_hat, y=oy_hat, vx=ovx_hat, vy=ovy_hat, radius=self.fp.max_extent_m))
            else:
                out.append(CircleState(x=ox_hat, y=oy_hat, vx=ovx_hat, vy=ovy_hat, radius=self.fp.radius_m + 0.05))
        for intr in self.intruders:
            if math.hypot(intr.x - ego.x, intr.y - ego.y) <= 9.0:
                if not self.occluded_los or self.mmap.has_line_of_sight(ego.x, ego.y, intr.x, intr.y):
                    out.append(CircleState(intr.x, intr.y, intr.vx, intr.vy, intr.radius))
        return out

    def _macro_coordinate(self) -> None:
        super()._macro_coordinate()  # type: ignore[misc]
        row = self.exo.slow_by_tick_robot[min(self.macro_tick, len(self.exo.slow_by_tick_robot) - 1)]
        for i, rid in enumerate(self.robot_ids):
            sf = row[i % len(row)]
            if self.spec.heterogeneous:
                sf *= self._het_speed_mult[rid]
            self.robots[rid].speed_factor = sf

    def step(self, controller: Any, *, controller_name: str = "repro") -> bool:
        # Optional all-direction blind-corner cross-traffic guard under hardened_shield
        if self.hardened_shield:
            def _wrapped_ctrl(sim_obj: Any, rid: str) -> tuple[float, float]:
                v_req, w_req = controller(sim_obj, rid)
                rb = sim_obj.robots[rid]
                if rb.v > 0.08 or v_req > 0.05:
                    obs_vis = sim_obj.get_perceived_circles(rid, clean=sim_obj.diag_clean_shield)
                    near = [o for o in obs_vis if math.hypot(o.x - rb.x, o.y - rb.y) < 3.4]
                    if near:
                        dv_r = MAX_DV_DT * DT_MICRO
                        dw_r = MAX_DW_DT * DT_MICRO
                        rx, ry, rth, rv, rw = rb.x, rb.y, rb.theta, rb.v, rb.omega
                        vc_eff = min(v_req, MAX_V_MPS * rb.speed_factor)
                        for s_j in (1, 2, 3):
                            rv = clip_val(rv + clip_val(vc_eff - rv, -dv_r, dv_r), 0.0, MAX_V_MPS)
                            rw = clip_val(rw + clip_val(w_req - rw, -dw_r, dw_r), -MAX_OMEGA_RADPS, MAX_OMEGA_RADPS)
                            rx += rv * math.cos(rth) * DT_MICRO
                            ry += rv * math.sin(rth) * DT_MICRO
                            rth = wrap_pi(rth + rw * DT_MICRO)
                            t_j = s_j * DT_MICRO
                            eps_j = 1.96 * math.hypot(sim_obj.obs_noise_pos_m + 0.08 * min(1.0, self.spec.info_delay_s), min(t_j, 1.0) * sim_obj.obs_noise_vel_mps)
                            obs_j = [CircleState(o.x + o.vx * t_j, o.y + o.vy * t_j, o.vx, o.vy, o.radius) for o in near]
                            if obstacle_surface_clearance(rx, ry, rth, obs_j, sim_obj.fp) < (0.19 + eps_j):
                                self._cross_guard_trips += 1
                                return 0.0, w_req
                return v_req, w_req

            done = super().step(_wrapped_ctrl, controller_name=controller_name)  # type: ignore[misc]
        else:
            done = super().step(controller, controller_name=controller_name)  # type: ignore[misc]

        if self.spec.service_cv > 1e-6:
            for rid in self.robot_ids:
                rb = self.robots[rid]
                if self._prev_srv_rem.get(rid, 0.0) <= 1e-6 and rb.service_rem_s > 1e-6 and rb.cur_task is not None:
                    rb.service_rem_s = self._task_srv_by_id.get(rb.cur_task.task_id, rb.service_rem_s)
                self._prev_srv_rem[rid] = rb.service_rem_s
        return done


class ReproPartialConeSim(ReproducibleUncMixin, UnifiedPartialConeSim):
    def __init__(self, mp: Any, backend: str, cscope: str, pro_flag: bool, spec: UncertaintySpec, exo: ExogenousTrajectory, *, hardened_shield: bool = True, **kw: Any) -> None:
        self._init_repro(spec, exo, hardened_shield=hardened_shield)
        kw["reservation_lag_s"] = max(float(kw.get("reservation_lag_s", 0.0)), spec.info_delay_s)
        super().__init__(mp, backend, cone_scope=cscope, proactive_enabled=pro_flag, **kw)


class ReproRLSim(ReproducibleUncMixin, UnifiedExecAwareRLSim):
    def __init__(self, mp: Any, mode_name: str, spec: UncertaintySpec, exo: ExogenousTrajectory, bundle: Any = None, *, hardened_shield: bool = True, **kw: Any) -> None:
        self._init_repro(spec, exo, hardened_shield=hardened_shield)
        kw["reservation_lag_s"] = max(float(kw.get("reservation_lag_s", 0.0)), spec.info_delay_s)
        super().__init__(mp, mode_name, bundle=bundle, **kw)


def _trace_hunt_worker(args: tuple[str, int, int]) -> dict[str, Any]:
    sc, sd, salt = args
    sd = assert_adaptive_non_blind(sd)
    spec = UncertaintySpec("U5_Coupled", "U5", heterogeneous=True, info_delay_s=0.8, cmd_delay_s=0.4, service_mean_s=2.8, service_cv=0.6)
    mp, nr, nt, hz, ekw = build_step6_scenario(sc)
    exo = build_exogenous_trajectory(sc, spec, sd, nr, nt, hz, ekw.get("disturb_slow_prob", 0.16), unc_salt_override=salt)
    sim = ReproPartialConeSim(mp, "S0_Rust_SIPP", "pdg_adaptive", True, spec, exo, hardened_shield=False, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    res = sim.run_episode(sim.build_controller(), controller_name=f"Hunt_{sc}_{sd}_{salt}")
    min_cl = min(sim._min_clear_samples) if sim._min_clear_samples else res.mean_min_clear_m
    return {
        "scenario": sc,
        "seed": sd,
        "salt": salt,
        "zero_col": bool(res.zero_collisions),
        "wall_col": int(res.wall_collisions),
        "peer_col": int(res.peer_collisions),
        "intr_col": int(res.intruder_collisions),
        "min_clear_m": round(float(min_cl), 5),
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
    }


def _repro_audit_worker(args: tuple[str, str, UncertaintySpec, int, bool, str]) -> dict[str, Any]:
    sc, arm, spec, sd, hardened, bpath = args
    sd = assert_adaptive_non_blind(sd)
    mp, nr, nt, hz, ekw = build_step6_scenario(sc)
    exo = build_exogenous_trajectory(sc, spec, sd, nr, nt, hz, ekw.get("disturb_slow_prob", 0.16))
    t0 = time.perf_counter()
    if arm == "C1_CPSAStar":
        sim = ReproPartialConeSim(mp, "C1_Rust_CPSAStar_L1T1", "none", False, spec, exo, hardened_shield=hardened, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    elif arm == "C3_CPSAStar_PartialCone":
        sim = ReproPartialConeSim(mp, "C1_Rust_CPSAStar_L1T1", "pdg_adaptive", True, spec, exo, hardened_shield=hardened, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    elif arm == "S1_SIPP_PartialCone":
        sim = ReproPartialConeSim(mp, "S0_Rust_SIPP", "pdg_adaptive", True, spec, exo, hardened_shield=hardened, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    elif arm == "H0_CPSGuidedSIPP_Cone":
        sim = ReproPartialConeSim(mp, "H0_CPS_Guided_SIPP", "pdg_adaptive", True, spec, exo, hardened_shield=hardened, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    else:
        with pathlib.Path(bpath).open("rb") as f:
            b = pickle.load(f)
        sim = ReproRLSim(mp, arm, spec, exo, bundle=b, hardened_shield=hardened, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)

    res = sim.run_episode(sim.build_controller(), controller_name=f"Task1_{arm}_{sc}")
    min_cl = min(sim._min_clear_samples) if sim._min_clear_samples else res.mean_min_clear_m
    return {
        "regime": spec.name,
        "scenario": sc,
        "arm": arm,
        "seed": sd,
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
        "zero_col": bool(res.zero_collisions),
        "wall_col": int(res.wall_collisions),
        "peer_col": int(res.peer_collisions),
        "intr_col": int(res.intruder_collisions),
        "min_clear_m": round(float(min_cl), 4),
        "wall_s": round(time.perf_counter() - t0, 2),
        "peak_rss_mb": get_peak_rss_mb(),
    }


def main() -> None:
    ADAPTIVE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()
    print("=== [Task 1.1] Freezing Pre-Audit 576 Manifest ===", flush=True)
    freeze_pre_audit_576_manifest()

    # 1.2 Prove bit-exact determinism across two different PYTHONHASHSEED worker processes
    print("=== [Task 1.2] Verifying PYTHONHASHSEED=1 vs 99999 Determinism ===", flush=True)
    det_cmd = (
        "from experiments.cpsa_adaptive_traffic.reproducibility_and_safety import "
        "build_exogenous_trajectory, ReproPartialConeSim; "
        "from experiments.care_unified_cpsa.unseen_statistical_confirmation import build_step6_scenario; "
        "from experiments.carl_decision_value.uncertainty_suite import UncertaintySpec; "
        "sp=UncertaintySpec('U5_Coupled','U5',heterogeneous=True,info_delay_s=0.8,cmd_delay_s=0.4,service_mean_s=2.8,service_cv=0.6); "
        "mp,nr,nt,hz,ekw=build_step6_scenario('Unseen_CrossDock_28x28'); "
        "exo=build_exogenous_trajectory('Unseen_CrossDock_28x28',sp,6301,nr,nt,hz,ekw['disturb_slow_prob']); "
        "sim=ReproPartialConeSim(mp,'S0_Rust_SIPP','pdg_adaptive',True,sp,exo,n_robots=nr,n_tasks=nt,horizon_s=60.0,seed=6301,robust_safety=True,**ekw); "
        "r=sim.run_episode(sim.build_controller(),controller_name='det'); "
        "print(r.completed_tasks, r.zero_collisions, round(min(sim._min_clear_samples), 8), round(sim.total_stalled_micro_steps, 4))"
    )
    outs_det = []
    for phs in ("1", "99999"):
        env = dict(**__import__("os").environ, PYTHONHASHSEED=phs)
        p = subprocess.run([sys.executable, "-c", det_cmd], capture_output=True, text=True, env=env, check=True)
        outs_det.append(p.stdout.strip())
    det_identical = outs_det[0] == outs_det[1]
    print(f"  Determinism PYTHONHASHSEED=1 vs 99999 identical={det_identical}: {outs_det}", flush=True)

    # 1.3 Capture failing U5 exogenous trace under old shield & verify closure under AdaptiveTrafficShieldProxy
    print("=== [Task 1.3] Hunting U5 Outlier Trace Under Old Shield ===", flush=True)
    hunt_jobs = [
        (sc, sd, salt)
        for sc in ("Unseen_AisleGrid_36x32", "Unseen_BotNeckHub_32x28")
        for sd in (6301, 6302)
        for salt in (101, 202, 303, 404, 505, 606)
    ]
    hunt_rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=6) as pool:
        for f in as_completed([pool.submit(_trace_hunt_worker, j) for j in hunt_jobs]):
            hunt_rows.append(f.result())
    outliers = [r for r in hunt_rows if not r["zero_col"]]
    print(f"  Captured U5 old-shield outliers: {len(outliers)} / {len(hunt_rows)} -> {outliers[:3]}", flush=True)

    closure_checks = []
    spec_u5 = UncertaintySpec("U5_Coupled", "U5", heterogeneous=True, info_delay_s=0.8, cmd_delay_s=0.4, service_mean_s=2.8, service_cv=0.6)
    saved_traces = []
    for o in outliers[:4]:
        sc_o, sd_o, sa_o = o["scenario"], o["seed"], o["salt"]
        mp, nr, nt, hz, ekw = build_step6_scenario(sc_o)
        exo = build_exogenous_trajectory(sc_o, spec_u5, sd_o, nr, nt, hz, ekw.get("disturb_slow_prob", 0.16), unc_salt_override=sa_o)
        saved_traces.append({"old_result": o, "exo": asdict(exo)})
        sim_fix = ReproPartialConeSim(mp, "S0_Rust_SIPP", "pdg_adaptive", True, spec_u5, exo, hardened_shield=True, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd_o, robust_safety=True, **ekw)
        res_fix = sim_fix.run_episode(sim_fix.build_controller(), controller_name="ClosedReplay")
        mc_fix = min(sim_fix._min_clear_samples) if sim_fix._min_clear_samples else res_fix.mean_min_clear_m
        closure_checks.append({
            "case": o,
            "fixed_zero_col": bool(res_fix.zero_collisions),
            "fixed_cols": [int(res_fix.wall_collisions), int(res_fix.peer_collisions), int(res_fix.intruder_collisions)],
            "fixed_min_clear_m": round(float(mc_fix), 5),
            "cross_guard_trips": int(sim_fix._cross_guard_trips),
        })
    (ADAPTIVE_OUT_DIR / "u5_failing_traces.json").write_text(json.dumps(saved_traces, indent=2), encoding="utf-8")

    # 1.4 Re-audit matched-trace paired stats across 6 unseen topologies x [U0, U3, U5] x [6301..6304]
    print("=== [Task 1.4] Matched-Trace Deterministic Paired Re-Audit (`S1`, `H0`, `RL_Guided` across 6 topologies) ===", flush=True)
    bpath = str(UNIFIED_OUT_DIR / "models" / "unified_rl_bundle.pkl")
    regimes = (
        UncertaintySpec("U0_Clean", "U0"),
        UncertaintySpec("U3_ServiceCV0.8", "U3", service_mean_s=3.0, service_cv=0.8),
        spec_u5,
    )
    scs = (
        "Unseen_CrossDock_28x28",
        "Unseen_MergeLoop_24x24",
        "Unseen_Chicane_18x18",
        "Unseen_BotNeckHub_32x28",
        "Unseen_AisleGrid_36x32",
        "Unseen_SpiralSort_30x30",
    )
    arms = ("S1_SIPP_PartialCone", "H0_CPSGuidedSIPP_Cone", "SMDP_DDQN_PureTD_GuidedSIPP")
    jobs = [(sc, a, sp, sd, True, bpath) for sp in regimes for sc in scs for a in arms for sd in (6301, 6302, 6303, 6304)]
    re_rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=6) as pool:
        for f in as_completed([pool.submit(_repro_audit_worker, j) for j in jobs]):
            re_rows.append(f.result())

    re_zero = all(r["zero_col"] for r in re_rows)
    re_summary: dict[str, Any] = {}
    re_stats: dict[str, Any] = {}
    for sp in regimes:
        re_summary[sp.name] = {}
        for a in arms:
            sub = [r for r in re_rows if r["regime"] == sp.name and r["arm"] == a]
            re_summary[sp.name][a] = {
                "comp_rate_mean": round(sum(r["comp_rate"] for r in sub) / len(sub), 4),
                "all_zero_col": all(r["zero_col"] for r in sub),
                "min_clear_m": min(r["min_clear_m"] for r in sub),
            }
        v_h0 = [r["comp_rate"] for r in sorted((x for x in re_rows if x["regime"] == sp.name and x["arm"] == "H0_CPSGuidedSIPP_Cone"), key=lambda z: (z["scenario"], z["seed"]))]
        v_s1 = [r["comp_rate"] for r in sorted((x for x in re_rows if x["regime"] == sp.name and x["arm"] == "S1_SIPP_PartialCone"), key=lambda z: (z["scenario"], z["seed"]))]
        v_rl = [r["comp_rate"] for r in sorted((x for x in re_rows if x["regime"] == sp.name and x["arm"] == "SMDP_DDQN_PureTD_GuidedSIPP"), key=lambda z: (z["scenario"], z["seed"]))]
        re_stats[sp.name] = {
            "H0_vs_S1_matched": _paired_stats(v_h0, v_s1),
            "RL_vs_H0_matched": _paired_stats(v_rl, v_h0),
        }

    report = {
        "wall_s": round(time.perf_counter() - t_all, 2),
        "determinism_cross_hashseed_identical": det_identical,
        "determinism_outputs": outs_det,
        "old_shield_u5_outliers_found": len(outliers),
        "old_shield_u5_outliers": outliers,
        "hardened_closure_replays": closure_checks,
        "matched_audit_total_runs": len(re_rows),
        "matched_audit_all_zero_col": re_zero,
        "matched_summary": re_summary,
        "matched_paired_stats": re_stats,
    }
    (ADAPTIVE_OUT_DIR / "task1_reproducibility_safety_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    md = [
        "# Task 1: Reproducibility Closure & U5 Safety Remediation Report",
        "",
        f"> **PYTHONHASHSEED 跨进程全一致**: `{det_identical}` | **旧护盾 U5 异常复现**: `{len(outliers)}/{len(hunt_rows)}` | **强化护盾匹配轨迹 216 局 ZeroCol**: `{re_zero}` | **总耗时**: `{report['wall_s']:.1f} s`",
        "",
        "## 一、旧护盾异常外生轨迹捕捉与严格重放闭环（非换干净种子绕过）",
        "| 场景 | Seed | Salt | 旧护盾 (W/P/I) | 旧最差净空 (m) | 强化护盾同轨迹 (W/P/I) | 修复后净空 (m) | 修复后 ZeroCol |",
        "|---|---:|---:|---|---:|---|---:|:---:|",
    ]
    for cc in closure_checks:
        c0 = cc["case"]
        md.append(
            f"| `{c0['scenario']}` | {c0['seed']} | {c0['salt']} | ({c0['wall_col']}/{c0['peer_col']}/{c0['intr_col']}) | {c0['min_clear_m']:.5f} | "
            f"({cc['fixed_cols'][0]}/{cc['fixed_cols'][1]}/{cc['fixed_cols'][2]}) | {cc['fixed_min_clear_m']:.5f} | `{cc['fixed_zero_col']}` |"
        )
    md.extend([
        "",
        "## 二、固定同源外生轨迹下 6 拓扑配对统计重审计（`216` 局全量零碰撞校验）",
        "| 工况 | `S1 SIPP+Cone` | `H0 CPSGuided+Cone` | `RL+GuidedSIPP` | `H0 vs S1` 配对差 (CI) | `RL vs H0` 配对差 (CI) | ZeroCol |",
        "|---|---:|---:|---:|---|---|:---:|",
    ])
    for sp in regimes:
        sm = re_summary[sp.name]
        st = re_stats[sp.name]
        zc = all(sm[a]["all_zero_col"] for a in arms)
        md.append(
            f"| `{sp.name}` | **{100*sm['S1_SIPP_PartialCone']['comp_rate_mean']:.2f}%** | **{100*sm['H0_CPSGuidedSIPP_Cone']['comp_rate_mean']:.2f}%** | "
            f"{100*sm['SMDP_DDQN_PureTD_GuidedSIPP']['comp_rate_mean']:.2f}% | "
            f"{st['H0_vs_S1_matched']['mean_diff']:+.4f} `{st['H0_vs_S1_matched']['ci95']}` | "
            f"{st['RL_vs_H0_matched']['mean_diff']:+.4f} `{st['RL_vs_H0_matched']['ci95']}` | `{zc}` |"
        )
    (ADAPTIVE_OUT_DIR / "task1_reproducibility_safety_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 1 Report -> {ADAPTIVE_OUT_DIR / 'task1_reproducibility_safety_report.md'}", flush=True)


if __name__ == "__main__":
    main()
