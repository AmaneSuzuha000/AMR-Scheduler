"""Stage 2 `WP-Motion` Unified Motion-Control & Safe-Corridor Library (`M0–M4` + Shared Kinematics).

Decouples global spatiotemporal route/corridor planning (`Structured AGV Mode`) from
local continuous free-space trajectory execution (`Free-Space AMR Mode`), providing
reusable motion controllers shared across Rust/Python continuous worlds and Gazebo 11 ODE:
  - `M0_SpinTurn_Polyline`: Legacy single-segment lookahead + strict `|err| > 0.65` stop-and-turn.
  - `M1_CurvReg_PurePursuit`: Multi-segment LOS-checked lookahead + curvature-regulated speed (`v(kappa)`).
  - `M2_Continuous_DWA`: Reachable `(v, w)` curved window evaluation with corridor & clearance scoring.
  - `M3_MPPI_TrajOpt`: Vectorized importance-weighted MPPI (`K=36, H=8`) with delay/slew compensation.
  - `M4_Curve_RAMP`: Geometry-gated bypass primitive selector without arbitrary `2.64 m` width cutoff.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Callable, Sequence

import numpy as np

from experiments.res_guided_avoidance.geometry_and_shield import (
    DT_MICRO,
    MAX_DV_DT,
    MAX_DW_DT,
    MAX_OMEGA_RADPS,
    MAX_V_MPS,
    CircleState,
    FootprintConfig,
    clip_val,
    obstacle_surface_clearance,
    wrap_pi,
)
from experiments.res_guided_avoidance.motion_primitives import generate_primitive_rollouts


@dataclass(frozen=True)
class KinematicLimits:
    """Shared chassis dynamics & corridor constraint configuration across backends."""

    dt: float = DT_MICRO
    max_v: float = MAX_V_MPS
    max_omega: float = MAX_OMEGA_RADPS
    accel_dv_dt: float = MAX_DV_DT
    decel_dv_dt: float = MAX_DV_DT
    ang_dw_dt: float = MAX_DW_DT
    lookahead_m: float = 2.10
    ssc_half_width_m: float = 1.60
    delay_comp_steps: int = 0


def point_seg_dist_and_proj(
    px: float, py: float, ax: float, ay: float, bx: float, by: float
) -> tuple[float, float, float, float]:
    """Return `(dist, t_proj in [0,1], closest_x, closest_y)` from point to segment `[a, b]`."""
    vx, vy = bx - ax, by - ay
    d2 = vx * vx + vy * vy
    if d2 <= 1e-12:
        return math.hypot(px - ax, py - ay), 0.0, ax, ay
    t = max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / d2))
    cx, cy = ax + t * vx, ay + t * vy
    return math.hypot(px - cx, py - cy), t, cx, cy


def compute_multiseg_lookahead(
    net: Any,
    route_nodes: Sequence[str],
    route_idx: int,
    x: float,
    y: float,
    lookahead_m: float = 2.10,
    los_fn: Callable[[float, float, float, float], bool] | None = None,
) -> tuple[float, float, float]:
    """Compute multi-segment LOS-safe rabbit target `(tx, ty)` and upcoming bend angle `bend_rad`.

    Walks forward from the projected point on active segment across subsequent segments until
    accumulating `lookahead_m`, rolling back to the corner vertex only if `los_fn` detects wall clipping.
    """
    if not route_nodes:
        return x, y, 0.0
    idx = max(0, min(int(route_idx), len(route_nodes) - 1))
    n_cur = net.node(route_nodes[idx])
    if idx + 1 >= len(route_nodes):
        return float(n_cur.x), float(n_cur.y), 0.0

    # Project onto active segment `[idx, idx+1]` (or `[idx-1, idx]` if approaching vertex `idx`)
    anchor_i = max(0, idx - 1) if idx > 0 else 0
    if idx > 0:
        n_prev = net.node(route_nodes[idx - 1])
        d_prev, t_prev, cx_p, cy_p = point_seg_dist_and_proj(x, y, n_prev.x, n_prev.y, n_cur.x, n_cur.y)
        n_nxt = net.node(route_nodes[idx + 1])
        d_next, t_next, cx_n, cy_n = point_seg_dist_and_proj(x, y, n_cur.x, n_cur.y, n_nxt.x, n_nxt.y)
        if d_next < d_prev:
            anchor_i, cx, cy, t_use = idx, cx_n, cy_n, t_next
        else:
            anchor_i, cx, cy, t_use = idx - 1, cx_p, cy_p, t_prev
    else:
        n_nxt = net.node(route_nodes[1])
        _, t_use, cx, cy = point_seg_dist_and_proj(x, y, n_cur.x, n_cur.y, n_nxt.x, n_nxt.y)
        anchor_i = 0

    rem = max(0.35, float(lookahead_m))
    tx, ty = float(cx), float(cy)
    cur_x, cur_y = float(cx), float(cy)
    bend_rad = 0.0

    k = anchor_i
    while k + 1 < len(route_nodes) and rem > 1e-4:
        nb = net.node(route_nodes[k + 1])
        seg_dx, seg_dy = float(nb.x) - cur_x, float(nb.y) - cur_y
        seg_len = math.hypot(seg_dx, seg_dy)
        if k + 2 < len(route_nodes):
            nc = net.node(route_nodes[k + 2])
            na = net.node(route_nodes[k])
            a1 = math.atan2(nb.y - na.y, nb.x - na.x)
            a2 = math.atan2(nc.y - nb.y, nc.x - nb.x)
            bend_rad = max(bend_rad, abs(wrap_pi(a2 - a1)))
        if seg_len >= rem:
            cand_x = cur_x + (seg_dx / max(1e-9, seg_len)) * rem
            cand_y = cur_y + (seg_dy / max(1e-9, seg_len)) * rem
            if los_fn is None or los_fn(x, y, cand_x, cand_y):
                tx, ty = cand_x, cand_y
            else:
                # Keep corner visible so curved arc rounds cleanly inside corridor
                cand_mid_x = 0.5 * (float(nb.x) + cur_x)
                cand_mid_y = 0.5 * (float(nb.y) + cur_y)
                tx, ty = (cand_mid_x, cand_mid_y) if los_fn(x, y, cand_mid_x, cand_mid_y) else (float(n_cur.x), float(n_cur.y))
            rem = 0.0
            break
        rem -= seg_len
        cur_x, cur_y = float(nb.x), float(nb.y)
        if los_fn is None or los_fn(x, y, cur_x, cur_y):
            tx, ty = cur_x, cur_y
        else:
            break
        k += 1

    return tx, ty, bend_rad


def corridor_deviation_m(net: Any, route_nodes: Sequence[str], route_idx: int, x: float, y: float) -> float:
    """Compute shortest Euclidean distance from `(x, y)` to the active route window `[idx-1 .. idx+3]`."""
    if not route_nodes:
        return 0.0
    if len(route_nodes) == 1:
        nd = net.node(route_nodes[0])
        return math.hypot(x - nd.x, y - nd.y)
    lo = max(0, int(route_idx) - 1)
    hi = min(len(route_nodes) - 1, int(route_idx) + 3)
    best = float("inf")
    for k in range(lo, hi):
        na, nb = net.node(route_nodes[k]), net.node(route_nodes[k + 1])
        d, _, _, _ = point_seg_dist_and_proj(x, y, na.x, na.y, nb.x, nb.y)
        if d < best:
            best = d
    return 0.0 if best == float("inf") else best


def m0_spinturn_step(
    x: float, y: float, theta: float, tx: float, ty: float, speed_cap: float, max_omega: float = MAX_OMEGA_RADPS
) -> tuple[float, float]:
    """`M0`: Baseline stop-and-turn rule (`v=0` if `|err| > 0.65`) on single target point."""
    err = wrap_pi(math.atan2(ty - y, tx - x) - theta)
    if abs(err) > 0.65:
        return 0.0, clip_val(2.2 * err, -max_omega, max_omega)
    v = clip_val(min(speed_cap, max(0.28, math.hypot(tx - x, ty - y) * 1.15)) * math.cos(0.45 * err), 0.0, speed_cap)
    return v, clip_val(1.9 * err, -max_omega, max_omega)


def m1_curvature_pure_pursuit(
    x: float,
    y: float,
    theta: float,
    tx: float,
    ty: float,
    bend_rad: float,
    speed_cap: float,
    obstacles: Sequence[CircleState] = (),
    limits: KinematicLimits = KinematicLimits(),
) -> tuple[float, float]:
    """`M1`: Continuous curvature-regulated Pure Pursuit (`w = v * 2*sin(alpha)/ld`, `v(kappa)`).

    Maintains forward velocity through 90-deg turns instead of SpinTurn stopping, spinning in
    place only when target lies cleanly behind (`|alpha| > 2.20 rad`).
    """
    dx, dy = tx - x, ty - y
    ld = max(0.55, math.hypot(dx, dy))
    alpha = wrap_pi(math.atan2(dy, dx) - theta)

    if abs(alpha) > 2.20:
        return 0.0, clip_val(2.3 * alpha, -limits.max_omega, limits.max_omega)

    kappa = (2.0 * math.sin(alpha)) / ld
    # Slow gently for both active path curvature and upcoming junction bend
    curv_factor = 1.0 + 0.95 * abs(kappa) + 0.35 * bend_rad
    v_nom = clip_val(speed_cap / curv_factor, 0.24, speed_cap)

    # Smooth proactive headway pacing when another obstacle sits in forward cone
    if obstacles:
        d_front = 5.0
        for obs in obstacles:
            odx, ody = obs.x - x, obs.y - y
            fwd = odx * math.cos(theta) + ody * math.sin(theta)
            lat = abs(-odx * math.sin(theta) + ody * math.cos(theta))
            if fwd > -0.15 and lat < 1.25:
                d_front = min(d_front, math.hypot(odx, ody) - obs.radius - 0.50)
        if d_front < 2.20:
            v_nom = min(v_nom, max(0.18, 0.52 * max(0.0, d_front)))

    w_cmd = clip_val(v_nom * kappa + 0.55 * alpha, -limits.max_omega, limits.max_omega)
    # If angular rate saturates near max_omega on a very sharp turn, proportionally taper linear speed
    if abs(kappa) > 1e-5 and abs(v_nom * kappa) > limits.max_omega:
        v_nom = clip_val(limits.max_omega / abs(kappa), 0.20, v_nom)
    return float(v_nom), float(w_cmd)


def m2_continuous_dwa(
    x: float,
    y: float,
    theta: float,
    v: float,
    omega: float,
    tx: float,
    ty: float,
    net: Any,
    route_nodes: Sequence[str],
    route_idx: int,
    obstacles: Sequence[CircleState],
    wall_fn: Callable[[float, float, float], float],
    fp: FootprintConfig = FootprintConfig(mode="capsule"),
    limits: KinematicLimits = KinematicLimits(),
) -> tuple[float, float]:
    """`M2`: Reachable `(v, w)` curved Dynamic Window controller inside Spatiotemporal Safe Corridor."""
    dv_up = limits.accel_dv_dt * limits.dt
    dv_dn = limits.decel_dv_dt * limits.dt
    dw_m = limits.ang_dw_dt * limits.dt

    v_lo = max(0.0, v - dv_dn)
    v_hi = min(limits.max_v, v + dv_up)
    w_lo = max(-limits.max_omega, omega - dw_m)
    w_hi = min(limits.max_omega, omega + dw_m)

    best_score = -1e12
    best_pair = (0.0, 0.0)
    hw_cap = limits.ssc_half_width_m

    for vi in range(5):
        vt = v_lo + (v_hi - v_lo) * (vi / 4.0)
        for wi in range(9):
            wt = w_lo + (w_hi - w_lo) * (wi / 8.0)
            px, py, pth, pv, pw = x, y, theta, v, omega
            min_c = 9.0
            for s in range(1, 7):
                step_dv = vt - pv
                lim_dv = dv_up if step_dv >= 0.0 else dv_dn
                pv = clip_val(pv + clip_val(step_dv, -lim_dv, lim_dv), 0.0, limits.max_v)
                pw = clip_val(pw + clip_val(wt - pw, -dw_m, dw_m), -limits.max_omega, limits.max_omega)
                px += pv * math.cos(pth) * limits.dt
                py += pv * math.sin(pth) * limits.dt
                pth = wrap_pi(pth + pw * limits.dt)
                wc = wall_fn(px, py, pth)
                min_c = min(min_c, wc)
                if obstacles:
                    t_lk = s * limits.dt
                    obs_s = [CircleState(o.x + o.vx * t_lk, o.y + o.vy * t_lk, o.vx, o.vy, o.radius) for o in obstacles]
                    min_c = min(min_c, obstacle_surface_clearance(px, py, pth, obs_s, fp))
                if min_c <= 0.06:
                    min_c = -1.0
                    break
            if min_c <= 0.0:
                continue
            d_goal = math.hypot(tx - px, ty - py)
            hdg = abs(wrap_pi(math.atan2(ty - py, tx - px) - pth))
            c_dev = max(0.0, corridor_deviation_m(net, route_nodes, route_idx, px, py) - hw_cap)
            score = -1.45 * d_goal - 0.35 * hdg + 0.55 * min(0.85, min_c) + 0.30 * (vt / limits.max_v) - 1.2 * (c_dev ** 2)
            if score > best_score:
                best_score = score
                best_pair = (vt, wt)
    return best_pair


class MPPIStateCache:
    """Per-robot stateful vectorized Model Predictive Path Integral (`M3_MPPI_TrajOpt`) controller."""

    def __init__(self, horizon: int = 8, n_samples: int = 36, seed: int = 17, temp: float = 0.75) -> None:
        self.H = int(horizon)
        self.K = int(n_samples)
        self.temp = float(temp)
        self._rng = np.random.default_rng(seed)
        self._nom: dict[str, np.ndarray] = {}  # rid -> shape (H, 2)

    def reset(self) -> None:
        self._nom.clear()

    def step(
        self,
        rid: str,
        x: float,
        y: float,
        theta: float,
        v: float,
        omega: float,
        tx: float,
        ty: float,
        net: Any,
        route_nodes: Sequence[str],
        route_idx: int,
        obstacles: Sequence[CircleState],
        wall_fn: Callable[[float, float, float], float] | None = None,
        limits: KinematicLimits = KinematicLimits(),
        speed_cap: float | None = None,
        ext_bias: tuple[float, float] | None = None,
    ) -> tuple[float, float]:
        """Optimize finite-horizon curved `(v, w)` trajectory minimizing time, clearance, & corridor drift."""
        v_cap = limits.max_v if speed_cap is None else min(limits.max_v, float(speed_cap))
        H, K = self.H, self.K
        dt = limits.dt

        # Warm-start nominal controls anchored around `M1` Pure Pursuit curve
        v_m1, w_m1 = m1_curvature_pure_pursuit(x, y, theta, tx, ty, 0.0, v_cap, obstacles, limits)
        if ext_bias is not None:
            v_m1 = clip_val(v_m1 + ext_bias[0], 0.0, v_cap)
            w_m1 = clip_val(w_m1 + ext_bias[1], -limits.max_omega, limits.max_omega)

        if rid not in self._nom:
            U = np.zeros((H, 2), dtype=float)
            U[:, 0] = v_m1
            U[:, 1] = w_m1
        else:
            prev = self._nom[rid]
            U = np.vstack([prev[1:], prev[-1:]])
            U[0, 0] = 0.55 * U[0, 0] + 0.45 * v_m1
            U[0, 1] = 0.55 * U[0, 1] + 0.45 * w_m1

        noise = np.empty((K, H, 2), dtype=float)
        noise[:, :, 0] = self._rng.normal(0.0, 0.18 * v_cap, size=(K, H))
        noise[:, :, 1] = self._rng.normal(0.0, 0.45, size=(K, H))
        noise[0] = 0.0  # preserve clean nominal trajectory as candidate 0
        noise[1, :, 0] = v_m1 - U[:, 0]
        noise[1, :, 1] = w_m1 - U[:, 1]

        U_k = U[None, :, :] + noise
        U_k[:, :, 0] = np.clip(U_k[:, :, 0], 0.0, v_cap)
        U_k[:, :, 1] = np.clip(U_k[:, :, 1], -limits.max_omega, limits.max_omega)

        # Predict initial state forward if actuator command transport lag is active
        px0, py0, th0, pv0, pw0 = float(x), float(y), float(theta), float(v), float(omega)
        for _ in range(max(0, limits.delay_comp_steps)):
            px0 += pv0 * math.cos(th0) * dt
            py0 += pv0 * math.sin(th0) * dt
            th0 = wrap_pi(th0 + pw0 * dt)

        px = np.full(K, px0, dtype=float)
        py = np.full(K, py0, dtype=float)
        th = np.full(K, th0, dtype=float)
        pv = np.full(K, pv0, dtype=float)
        pw = np.full(K, pw0, dtype=float)
        costs = np.zeros(K, dtype=float)

        dv_up = limits.accel_dv_dt * dt
        dv_dn = limits.decel_dv_dt * dt
        dw_m = limits.ang_dw_dt * dt

        # Corridor active segments `(ax, ay) -> (bx, by)` in numpy form for fast vectorized SSC bounds
        lo = max(0, int(route_idx) - 1)
        hi = min(len(route_nodes) - 1, int(route_idx) + 3)
        segs = []
        for si in range(lo, hi):
            na, nb = net.node(route_nodes[si]), net.node(route_nodes[si + 1])
            segs.append((float(na.x), float(na.y), float(nb.x), float(nb.y)))

        if obstacles:
            ox0 = np.array([o.x for o in obstacles], dtype=float)[None, :]
            oy0 = np.array([o.y for o in obstacles], dtype=float)[None, :]
            ovx = np.array([o.vx for o in obstacles], dtype=float)[None, :]
            ovy = np.array([o.vy for o in obstacles], dtype=float)[None, :]
            orad = np.array([o.radius for o in obstacles], dtype=float)[None, :]

        prev_v = np.full(K, pv0, dtype=float)
        prev_w = np.full(K, pw0, dtype=float)
        hw = limits.ssc_half_width_m

        for s in range(H):
            vt = U_k[:, s, 0]
            wt = U_k[:, s, 1]
            dv_req = vt - pv
            lim_v = np.where(dv_req >= 0.0, dv_up, dv_dn)
            pv = np.clip(pv + np.clip(dv_req, -lim_v, lim_v), 0.0, v_cap)
            pw = np.clip(pw + np.clip(wt - pw, -dw_m, dw_m), -limits.max_omega, limits.max_omega)

            px = px + pv * np.cos(th) * dt
            py = py + pv * np.sin(th) * dt
            th = th + pw * dt

            # Smoothness + energy/re-accel penalty (heavily discourages choppy stop-go oscillations)
            costs += 0.14 * ((pv - prev_v) ** 2) + 0.08 * ((pw - prev_w) ** 2)
            prev_v, prev_w = pv, pw

            # Fast two-disc vectorized obstacle clearance
            if obstacles:
                t_s = (s + 1 + max(0, limits.delay_comp_steps)) * dt
                ox = ox0 + ovx * t_s
                oy = oy0 + ovy * t_s
                ct = 0.15 * np.cos(th)[:, None]
                st = 0.15 * np.sin(th)[:, None]
                d1 = np.hypot(px[:, None] + ct - ox, py[:, None] + st - oy)
                d2 = np.hypot(px[:, None] - ct - ox, py[:, None] - st - oy)
                clr = np.min(np.minimum(d1, d2) - (0.45 + orad), axis=1)
                costs += np.where(clr < 0.08, 650.0, np.where(clr < 0.42, 7.5 * ((0.42 - clr) ** 2), 0.0))

            # Vectorized Spatiotemporal Safe Corridor bound penalty
            if segs:
                min_d = np.full(K, 1e6, dtype=float)
                for ax, ay, bx, by in segs:
                    vx_s, vy_s = bx - ax, by - ay
                    den = max(1e-12, vx_s * vx_s + vy_s * vy_s)
                    tp = np.clip(((px - ax) * vx_s + (py - ay) * vy_s) / den, 0.0, 1.0)
                    ds = np.hypot(px - (ax + tp * vx_s), py - (ay + tp * vy_s))
                    min_d = np.minimum(min_d, ds)
                exc = np.maximum(0.0, min_d - hw)
                costs += 9.5 * (exc ** 2) + np.where(min_d > (hw + 0.65), 180.0, 0.0)

        # Check exact wall_clearance on sampled endpoints & mid-horizon only on top-16 lowest-cost paths
        top_idx = np.argsort(costs)[:16]
        if wall_fn is not None:
            for ki in top_idx:
                wc_end = wall_fn(float(px[ki]), float(py[ki]), float(wrap_pi(th[ki])))
                # Also check 1-step immediate wall clearance to prevent rear capsule tail swing at corners
                px1 = px0 + min(v_cap, max(0.0, float(U_k[ki, 0, 0]))) * math.cos(th0) * dt
                py1 = py0 + min(v_cap, max(0.0, float(U_k[ki, 0, 0]))) * math.sin(th0) * dt
                th1 = wrap_pi(th0 + float(U_k[ki, 0, 1]) * dt)
                wc_1 = wall_fn(px1, py1, th1)
                wc_m = min(wc_end, wc_1)
                if wc_m < 0.04:
                    costs[ki] += 650.0
                elif wc_m < 0.25:
                    costs[ki] += 24.0 * ((0.25 - wc_m) ** 2)

        # Terminal progress & heading cost toward multi-segment target
        d_term = np.hypot(tx - px, ty - py)
        ang_err = np.abs(np.arctan2(np.sin(np.arctan2(ty - py, tx - px) - th), np.cos(np.arctan2(ty - py, tx - px) - th)))
        costs += 3.4 * d_term + 0.40 * ang_err - 0.18 * np.mean(U_k[:, :, 0], axis=1)

        c_min = float(np.min(costs))
        w_prob = np.exp(-(costs - c_min) / max(0.05, self.temp))
        w_sum = float(np.sum(w_prob))
        if w_sum <= 1e-12 or not np.isfinite(w_sum):
            return v_m1, w_m1
        w_prob = w_prob / w_sum
        U_new = np.sum(w_prob[:, None, None] * U_k, axis=0)
        U_new[:, 0] = np.clip(U_new[:, 0], 0.0, v_cap)
        U_new[:, 1] = np.clip(U_new[:, 1], -limits.max_omega, limits.max_omega)
        self._nom[rid] = U_new
        return float(U_new[0, 0]), float(U_new[0, 1])


def m4_curve_ramp(
    sim: Any,
    rid: str,
    tx: float,
    ty: float,
    corridor_hw: float = 1.65,
) -> tuple[float, float]:
    """`M4`: Refurbished 6-primitive curved RAMP lifting arbitrary width cutoff via exact geometry check."""
    rb = sim.robots[rid]
    obs_vis = sim.get_perceived_circles(rid)
    dx_t, dy_t = tx - rb.x, ty - rb.y
    t_len = math.hypot(dx_t, dy_t)
    ux, uy = (dx_t / t_len, dy_t / t_len) if t_len > 1e-6 else (math.cos(rb.theta), math.sin(rb.theta))

    specs = (
        ("FOLLOW", 1.05, 0.0),
        ("ACCELERATE", 1.30, 0.0),
        ("DECELERATE", 0.50, 0.0),
        ("BRAKE_WAIT", 0.00, 0.0),
        ("BYPASS_LEFT", 0.85, +0.65),
        ("BYPASS_RIGHT", 0.85, -0.65),
    )
    dv_max = MAX_DV_DT * DT_MICRO
    dw_max = MAX_DW_DT * DT_MICRO
    best_sc = -1e12
    best_cmd: tuple[float, float] | None = None

    for _, v_nom, lat_off in specs:
        if abs(lat_off) > corridor_hw:
            continue
        gx = tx - uy * lat_off
        gy = ty + ux * lat_off
        err0 = wrap_pi(math.atan2(gy - rb.y, gx - rb.x) - rb.theta)
        v_cmd0 = 0.0 if v_nom <= 1e-3 else clip_val(v_nom / (1.0 + 0.55 * abs(err0)), 0.25, MAX_V_MPS)
        w_cmd0 = clip_val(2.2 * err0, -MAX_OMEGA_RADPS, MAX_OMEGA_RADPS) if v_nom > 1e-3 else 0.0

        px, py, pth, pv, pw = rb.x, rb.y, rb.theta, rb.v, rb.omega
        min_wc = 9.0
        min_oc = 9.0
        for s in range(1, 9):
            err_s = wrap_pi(math.atan2(gy - py, gx - px) - pth)
            vt = 0.0 if v_nom <= 1e-3 else clip_val(v_nom / (1.0 + 0.55 * abs(err_s)), 0.25, MAX_V_MPS)
            wt = clip_val(2.2 * err_s, -MAX_OMEGA_RADPS, MAX_OMEGA_RADPS) if v_nom > 1e-3 else 0.0
            pv = clip_val(pv + clip_val(vt - pv, -dv_max, dv_max), 0.0, MAX_V_MPS)
            pw = clip_val(pw + clip_val(wt - pw, -dw_max, dw_max), -MAX_OMEGA_RADPS, MAX_OMEGA_RADPS)
            px += pv * math.cos(pth) * DT_MICRO
            py += pv * math.sin(pth) * DT_MICRO
            pth = wrap_pi(pth + pw * DT_MICRO)
            wc = sim.mmap.wall_clearance(px, py, pth, sim.fp)
            if wc < min_wc:
                min_wc = wc
            if obs_vis:
                t_lk = s * DT_MICRO
                obs_s = [CircleState(o.x + o.vx * t_lk, o.y + o.vy * t_lk, o.vx, o.vy, o.radius) for o in obs_vis]
                oc = obstacle_surface_clearance(px, py, pth, obs_s, sim.fp)
                if oc < min_oc:
                    min_oc = oc
        if min_wc < 0.045:
            continue
        is_brake = (v_nom <= 1e-3)
        safe_clr_bonus = 1.10 * min(0.45, min_oc)
        wait_pen = (0.55 if (is_brake and min_oc > 0.22) else 0.0)
        sc = safe_clr_bonus - 1.35 * math.hypot(tx - px, ty - py) + 0.45 * (v_cmd0 / MAX_V_MPS) - (0.35 if abs(lat_off) > 0 else 0.0) - wait_pen
        if sc > best_sc:
            best_sc = sc
            best_cmd = (v_cmd0, w_cmd0)

    if best_cmd is not None:
        return best_cmd
    return m1_curvature_pure_pursuit(rb.x, rb.y, rb.theta, tx, ty, 0.0, MAX_V_MPS, obs_vis)
