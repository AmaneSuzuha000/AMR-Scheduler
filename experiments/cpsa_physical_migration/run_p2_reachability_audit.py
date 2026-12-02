"""P2: Physical Reachability & Dead-End Bay/Spur Audit (`Workshop_v1` & Grid Narrow Channels).

Determines whether `Workshop_v1` failures stem from:
  1. Geometric infeasibility (capsule envelope vs `width_m = 2.2 m` / `1.6 m` exit offset),
  2. Unicycle kinematics constraints (`v >= 0` no-reverse vs spin-in-place vs slow reverse),
  3. Tracking bug (`metric_world._advance_route_cursor` straight chord ignoring `lane.centerline`), or
  4. Contention/locking bug (`Q_*/R_* cap=2` / missing bay-spur atomic exclusion).

Usage:
    python -B -m experiments.cpsa_physical_migration.run_p2_reachability_audit
"""

from __future__ import annotations

import json
import math
import pathlib
import sys
import time
from typing import Any, Callable

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.workshop import WorkshopScene
from experiments.res_guided_avoidance.geometry_and_shield import (
    BrakingInvariantShield,
    CircleState,
    DT_MICRO,
    FootprintConfig,
    MAX_DV_DT,
    MAX_DW_DT,
    MAX_OMEGA_RADPS,
    MAX_V_MPS,
    SUBSTEPS_DEFAULT,
    clip_val,
    pair_robot_clearance,
    wrap_pi,
)
from experiments.res_guided_avoidance.gate1_headroom_audit import m2_res_margin_selector
from experiments.res_guided_avoidance.metric_world import (
    MetricMap,
    MultiRobotUnicycleSim,
    build_workshop_metric_map,
)
from experiments.stp_research_reset.audit_env import ExecutionAuditSim
from experiments.stp_research_reset.upper_planners import u1a_plan_fn

OUT_DIR = ROOT / "out" / "cpsa_physical_migration"


def extract_workshop_centerlines(sc: WorkshopScene) -> dict[tuple[str, str], tuple[tuple[float, float], ...]]:
    """Map directed `(u, v)` to exact metric `lane.centerline` polyline points."""
    out: dict[tuple[str, str], tuple[tuple[float, float], ...]] = {}
    for lane in sc.lanes:
        pts = tuple((float(px), float(py)) for px, py in lane.centerline)
        if len(pts) >= 2:
            out[(lane.src, lane.dst)] = pts
            if lane.two_way:
                out[(lane.dst, lane.src)] = tuple(reversed(pts))
    return out


def expand_route_polyline(
    route_nodes: list[str],
    mmap: MetricMap,
    centerlines: dict[tuple[str, str], tuple[tuple[float, float], ...]],
) -> list[tuple[float, float]]:
    """Build full metric polyline following actual `lane.centerline` vertices."""
    if not route_nodes:
        return []
    pts: list[tuple[float, float]] = []
    net = mmap.network
    n0 = net.node(route_nodes[0])
    pts.append((float(n0.x), float(n0.y)))
    for u, v in zip(route_nodes[:-1], route_nodes[1:]):
        cl = centerlines.get((u, v))
        if cl and len(cl) >= 2:
            for px, py in cl[1:]:
                if math.hypot(px - pts[-1][0], py - pts[-1][1]) > 1e-4:
                    pts.append((float(px), float(py)))
        else:
            nv = net.node(v)
            px, py = float(nv.x), float(nv.y)
            if math.hypot(px - pts[-1][0], py - pts[-1][1]) > 1e-4:
                pts.append((px, py))
    return pts


def advance_polyline_target(
    x: float,
    y: float,
    poly: list[tuple[float, float]],
    cursor_idx: int,
    *,
    waypoint_tol_m: float = 0.60,
    lookahead_m: float = 1.35,
) -> tuple[float, float, int]:
    """Project `(x, y)` onto multi-segment `poly` cleanly and return `(tx, ty, new_cursor)`."""
    idx = min(max(0, cursor_idx), max(0, len(poly) - 1))
    while idx + 1 < len(poly):
        nx, ny = poly[idx + 1]
        if math.hypot(nx - x, ny - y) <= waypoint_tol_m:
            idx += 1
        else:
            break
    if idx + 1 < len(poly):
        ax, ay = poly[idx]
        bx, by = poly[idx + 1]
        dx, dy = bx - ax, by - ay
        seg_len = math.hypot(dx, dy)
        if seg_len > 1e-6:
            t_proj = clip_val(((x - ax) * dx + (y - ay) * dy) / (seg_len * seg_len), 0.0, 1.0)
            s_tgt = min(seg_len, t_proj * seg_len + lookahead_m)
            al = s_tgt / seg_len
            return ax + al * dx, ay + al * dy, idx
        return bx, by, idx
    return poly[-1][0], poly[-1][1], idx


def audit_static_envelope_clearances(mmap: MetricMap, fp: FootprintConfig) -> dict[str, Any]:
    """Scan min rotated wall clearance at all Workshop nodes and W->R exit corners."""
    min_node_clr = 9.0
    worst_node = ""
    spur_clearances: dict[str, float] = {}
    for nid, nd in sorted(mmap.network.nodes.items()):
        worst_theta_c = min(
            mmap.wall_clearance(float(nd.x), float(nd.y), (k / 16.0) * math.pi, fp)
            for k in range(16)
        )
        if worst_theta_c < min_node_clr:
            min_node_clr = worst_theta_c
            worst_node = nid
        if nid.startswith(("W_", "D_", "Q_", "R_")):
            spur_clearances[nid] = round(worst_theta_c, 4)

    # Compute corner clearance along 4-point W_* -> R_* bypass polylines
    sc = WorkshopScene.load()
    cls = extract_workshop_centerlines(sc)
    worst_bypass_clr = 9.0
    worst_bypass_name = ""
    for (u, v), pts in cls.items():
        if u.startswith("W_") and v.startswith("R_"):
            c_min = min(
                mmap.wall_clearance(px, py, (k / 8.0) * math.pi, fp)
                for (px, py) in pts
                for k in range(8)
            )
            if c_min < worst_bypass_clr:
                worst_bypass_clr = c_min
                worst_bypass_name = f"{u}->{v}"

    # Two SCOUT Minis side by side in hw=1.10m (2.2m total lane width) vs hw=1.50m (3.0m)
    min_pass_gap_22 = 2.2 - 2.0 * (2.0 * fp.radius_m)  # lateral widths
    min_pass_gap_30 = 3.0 - 2.0 * (2.0 * fp.radius_m)
    return {
        "footprint": {"mode": fp.mode, "radius_m": fp.radius_m, "half_offset_m": fp.half_offset_m, "width_m": 2 * fp.radius_m, "length_m": 2 * (fp.radius_m + fp.half_offset_m)},
        "min_rotated_node_clearance_m": round(min_node_clr, 4),
        "worst_node": worst_node,
        "min_spur_node_clearance_m": round(min(spur_clearances.values()), 4),
        "worst_wr_bypass_corner_clearance_m": round(worst_bypass_clr, 4),
        "worst_wr_bypass": worst_bypass_name,
        "two_robot_side_by_side_total_gap_2p2m_corridor_m": round(min_pass_gap_22, 3),
        "two_robot_side_by_side_total_gap_3p0m_corridor_m": round(min_pass_gap_30, 3),
        "side_by_side_2p2m_meets_shield_0p18m": bool(min_pass_gap_22 >= 0.24),
    }


def _simulate_single_bay_loop(
    mmap: MetricMap,
    centerlines: dict[tuple[str, str], tuple[tuple[float, float], ...]],
    bay_stem: str,
    mode: str,
    *,
    use_shield: bool = True,
    max_s: float = 120.0,
) -> dict[str, Any]:
    """Run one robot through `J -> R_bay -> Q_bay -> D_bay -> W_bay -> R_bay -> J` under K0..K3."""
    net = mmap.network
    w_id, r_id, q_id, d_id = f"W_{bay_stem}", f"R_{bay_stem}", f"Q_{bay_stem}", f"D_{bay_stem}"
    j_nbrs = [e.dst for e in net.out_edges(r_id) if e.dst != q_id and e.dst != w_id]
    j_id = j_nbrs[0]

    # Inbound leg -> pickup W_bay, outbound exit via W_bay -> R_bay -> J (or reverse under K3 if no exit loop)
    route = [j_id, r_id, q_id, d_id, w_id, r_id, j_id]
    use_poly = (mode != "K0_Chord_FwdOnly")
    if use_poly:
        poly = expand_route_polyline(route, mmap, centerlines)
    else:
        poly = [(float(net.node(nid).x), float(net.node(nid).y)) for nid in route]

    fp = FootprintConfig(mode="capsule", radius_m=0.45, half_offset_m=0.15)
    shield = BrakingInvariantShield(footprint=fp, hard_min_clear_m=0.18, wall_min_clear_m=0.03, horizon_steps=14, dt=DT_MICRO)

    nx0, ny0 = poly[0]
    nx1, ny1 = poly[1]
    x, y = nx0, ny0
    theta = math.atan2(ny1 - ny0, nx1 - nx0)
    v, omega = 0.0, 0.0
    cursor = 0
    wall_cols = 0
    shield_hits = 0
    shield_inf = 0
    min_wc = 9.0
    t_s = 0.0
    reached_w = False
    completed = False
    dv_max = MAX_DV_DT * DT_MICRO
    dw_max = MAX_DW_DT * DT_MICRO

    w_node = net.node(w_id)
    n_steps = int(round(max_s / DT_MICRO))
    for _ in range(n_steps):
        if not reached_w and math.hypot(x - w_node.x, y - w_node.y) <= 0.70:
            reached_w = True
        tx, ty, cursor = advance_polyline_target(x, y, poly, cursor, waypoint_tol_m=0.60, lookahead_m=1.25)
        if cursor >= len(poly) - 1 and math.hypot(x - poly[-1][0], y - poly[-1][1]) <= 0.65:
            completed = True
            break

        dx, dy = tx - x, ty - y
        dist = math.hypot(dx, dy)
        tgt_yaw = math.atan2(dy, dx) if dist > 1e-4 else theta
        hdg_err = wrap_pi(tgt_yaw - theta)

        if mode == "K2_Polyline_SpinTurn" and abs(hdg_err) > 0.65:
            v_cmd = 0.0
            w_cmd = clip_val(2.2 * hdg_err, -MAX_OMEGA_RADPS, MAX_OMEGA_RADPS)
        elif mode == "K3_Polyline_Reversible" and abs(hdg_err) > 2.25 and dist < 4.0:
            # Reversible rear backing when target is behind ego and within bay exit stub
            back_err = wrap_pi((tgt_yaw + math.pi) - theta)
            v_cmd = -clip_val(0.45 * dist, 0.20, 0.55)
            w_cmd = clip_val(1.8 * back_err, -MAX_OMEGA_RADPS, MAX_OMEGA_RADPS)
        else:
            # Mirror MultiRobotUnicycleSim / PurePursuit forward tracking
            v_cmd = clip_val(1.05 * max(0.05, math.cos(0.5 * hdg_err)), 0.0, MAX_V_MPS)
            if abs(hdg_err) > 1.25 and mode == "K0_Chord_FwdOnly":
                v_cmd = 0.25
            w_cmd = clip_val(1.8 * hdg_err, -MAX_OMEGA_RADPS, MAX_OMEGA_RADPS)

        if use_shield:
            if v_cmd < 0.0:
                # Reverse swept safety check against walls
                px, py, pth, pv, pw = x, y, theta, v, omega
                sh_ok = True
                for s_k in range(1, 10):
                    tgt_v = v_cmd if s_k == 1 else 0.0
                    pv = clip_val(pv + clip_val(tgt_v - pv, -dv_max, dv_max), -0.55, MAX_V_MPS)
                    pw = clip_val(pw + clip_val((w_cmd if s_k <= 2 else 0.0) - pw, -dw_max, dw_max), -MAX_OMEGA_RADPS, MAX_OMEGA_RADPS)
                    px += pv * math.cos(pth) * DT_MICRO
                    py += pv * math.sin(pth) * DT_MICRO
                    pth = wrap_pi(pth + pw * DT_MICRO)
                    if mmap.wall_clearance(px, py, pth, fp) < 0.03:
                        sh_ok = False
                        break
                if not sh_ok:
                    v_cmd, w_cmd = 0.0, 0.0
                    shield_hits += 1
            else:
                sh = shield.filter(
                    x=x, y=y, theta=theta, v=max(0.0, v), omega=omega,
                    v_cmd=max(0.0, v_cmd), omega_cmd=w_cmd,
                    obstacles=(), wall_fn=lambda px, py, pth: mmap.wall_clearance(px, py, pth, fp),
                    center_w=w_cmd,
                    ref_heading_err_fn=lambda px, py, pth, _tx=tx, _ty=ty: wrap_pi(math.atan2(_ty - py, _tx - px) - pth),
                )
                if sh.intervened:
                    shield_hits += 1
                if sh.infeasible:
                    shield_inf += 1
                v_cmd, w_cmd = sh.v_cmd, sh.omega_cmd

        min_v_allowed = -0.55 if mode == "K3_Polyline_Reversible" else 0.0
        px0, py0, pth0 = x, y, theta
        v = clip_val(v + clip_val(v_cmd - v, -dv_max, dv_max), min_v_allowed, MAX_V_MPS)
        omega = clip_val(omega + clip_val(w_cmd - omega, -dw_max, dw_max), -MAX_OMEGA_RADPS, MAX_OMEGA_RADPS)
        x += v * math.cos(theta) * DT_MICRO
        y += v * math.sin(theta) * DT_MICRO
        theta = wrap_pi(theta + omega * DT_MICRO)
        for k in range(1, SUBSTEPS_DEFAULT + 1):
            al = k / float(SUBSTEPS_DEFAULT)
            ix = px0 + (x - px0) * al
            iy = py0 + (y - py0) * al
            ith = wrap_pi(pth0 + wrap_pi(theta - pth0) * al)
            wc = mmap.wall_clearance(ix, iy, ith, fp)
            if wc < min_wc:
                min_wc = wc
            if wc <= 0.0:
                wall_cols += 1
        t_s += DT_MICRO

    return {
        "bay": bay_stem,
        "mode": mode,
        "reached_w": reached_w,
        "completed_loop": completed,
        "dur_s": round(t_s, 2),
        "wall_collisions": wall_cols,
        "shield_hits": shield_hits,
        "shield_infeasible": shield_inf,
        "min_wall_clear_m": round(min_wc, 4),
    }


def _simulate_two_robot_bay_contention(
    mmap: MetricMap,
    centerlines: dict[tuple[str, str], tuple[tuple[float, float], ...]],
    bay_stem: str,
    policy_mode: str,
    *,
    max_s: float = 180.0,
) -> dict[str, Any]:
    """Test two robots accessing same `W_bay` simultaneously under spur contention."""
    net = mmap.network
    w_id, r_id, q_id, d_id = f"W_{bay_stem}", f"R_{bay_stem}", f"Q_{bay_stem}", f"D_{bay_stem}"
    j_id = [e.dst for e in net.out_edges(r_id) if e.dst != q_id and e.dst != w_id][0]
    j_nbrs = [e.dst for e in net.out_edges(j_id) if e.dst != r_id]
    s0 = j_nbrs[0] if j_nbrs else j_id
    s1 = j_nbrs[1] if len(j_nbrs) > 1 else r_id

    fp = FootprintConfig(mode="capsule", radius_m=0.45, half_offset_m=0.15)
    shield = BrakingInvariantShield(footprint=fp, hard_min_clear_m=0.18, wall_min_clear_m=0.03, horizon_steps=14, dt=DT_MICRO)

    # R0 starts at D_bay (heading out via W_bay -> R_bay -> s0 OR trying straight back D->Q->R),
    # R1 starts outside bay (s1 -> J -> R_bay -> Q_bay -> D_bay -> W_bay -> R_bay -> s1).
    if policy_mode == "B0_NoLock_BackOutThruSpur":
        poly0 = expand_route_polyline([d_id, q_id, r_id, j_id, s0], mmap, centerlines)
        poly1 = expand_route_polyline([s1, j_id, r_id, q_id, d_id, w_id, r_id, j_id, s1], mmap, centerlines)
    elif policy_mode == "B1_ExitBypass_NoLock":
        poly0 = expand_route_polyline([d_id, w_id, r_id, j_id, s0], mmap, centerlines)
        poly1 = expand_route_polyline([s1, j_id, r_id, q_id, d_id, w_id, r_id, j_id, s1], mmap, centerlines)
    elif policy_mode == "B2_AtomicSpurLock_ExitBypass":
        poly0 = expand_route_polyline([d_id, w_id, r_id, j_id, s0], mmap, centerlines)
        poly1 = expand_route_polyline([s1, j_id, r_id, q_id, d_id, w_id, r_id, j_id, s1], mmap, centerlines)
    else:
        raise ValueError(policy_mode)

    def _init_r(poly: list[tuple[float, float]]) -> dict[str, Any]:
        return {
            "x": poly[0][0],
            "y": poly[0][1],
            "theta": math.atan2(poly[1][1] - poly[0][1], poly[1][0] - poly[0][0]),
            "v": 0.0,
            "omega": 0.0,
            "poly": poly,
            "cursor": 0,
            "done": False,
            "t_done": None,
        }

    st = {"R0": _init_r(poly0), "R1": _init_r(poly1)}
    spur_coords = [(net.node(nid).x, net.node(nid).y) for nid in (r_id, q_id, d_id, w_id)]
    spur_holder: str | None = "R0" if policy_mode == "B2_AtomicSpurLock_ExitBypass" else None
    r_nd = net.node(r_id)

    wall_cols = 0
    peer_cols = 0
    dv_max = MAX_DV_DT * DT_MICRO
    dw_max = MAX_DW_DT * DT_MICRO
    t_s = 0.0
    for _ in range(int(round(max_s / DT_MICRO))):
        if spur_holder == "R0" and (st["R0"]["done"] or (st["R0"]["cursor"] >= len(poly0) - 2 and math.hypot(st["R0"]["x"] - net.node(j_id).x, st["R0"]["y"] - net.node(j_id).y) > 2.2)):
            spur_holder = None
        if spur_holder == "R1" and (st["R1"]["done"] or (st["R1"]["cursor"] >= len(poly1) - 2 and math.hypot(st["R1"]["x"] - net.node(j_id).x, st["R1"]["y"] - net.node(j_id).y) > 2.2)):
            spur_holder = None
        if policy_mode == "B2_AtomicSpurLock_ExitBypass" and spur_holder is None and not st["R1"]["done"] and st["R1"]["cursor"] <= 2:
            if math.hypot(st["R1"]["x"] - r_nd.x, st["R1"]["y"] - r_nd.y) < 5.5:
                spur_holder = "R1"

        cmds: dict[str, tuple[float, float]] = {}
        for rid in ("R0", "R1"):
            rb = st[rid]
            opp = st["R1" if rid == "R0" else "R0"]
            if rb["done"]:
                cmds[rid] = (0.0, 0.0)
                continue
            tx, ty, rb["cursor"] = advance_polyline_target(rb["x"], rb["y"], rb["poly"], rb["cursor"], waypoint_tol_m=0.60, lookahead_m=1.25)
            if rb["cursor"] >= len(rb["poly"]) - 1 and math.hypot(rb["x"] - rb["poly"][-1][0], rb["y"] - rb["poly"][-1][1]) <= 0.65:
                rb["done"] = True
                rb["t_done"] = round(t_s, 2)
                cmds[rid] = (0.0, 0.0)
                continue

            # Bay-spur atomic admission gate: hold only inbound requester (`rid == "R1"` before entry)
            # strictly upstream of `j_id`, never blocking an exiting robot downstream on the main aisle.
            if policy_mode == "B2_AtomicSpurLock_ExitBypass" and rid == "R1" and rb["cursor"] <= 2 and spur_holder not in (None, rid):
                in_spur = min(math.hypot(rb["x"] - sx, rb["y"] - sy) for sx, sy in spur_coords) < 2.2
                dist_r = math.hypot(rb["x"] - r_nd.x, rb["y"] - r_nd.y)
                if not in_spur and 3.8 <= dist_r <= 6.2:
                    cmds[rid] = (0.0, 0.0)
                    continue

            hdg_err = wrap_pi(math.atan2(ty - rb["y"], tx - rb["x"]) - rb["theta"])
            if abs(hdg_err) > 0.65:
                v_cmd, w_cmd = 0.0, clip_val(2.2 * hdg_err, -MAX_OMEGA_RADPS, MAX_OMEGA_RADPS)
            else:
                v_cmd = clip_val(1.05 * math.cos(0.5 * hdg_err), 0.0, MAX_V_MPS)
                w_cmd = clip_val(1.8 * hdg_err, -MAX_OMEGA_RADPS, MAX_OMEGA_RADPS)

            obs = [
                CircleState(
                    x=opp["x"] + sgn * fp.half_offset_m * math.cos(opp["theta"]),
                    y=opp["y"] + sgn * fp.half_offset_m * math.sin(opp["theta"]),
                    vx=opp["v"] * math.cos(opp["theta"]),
                    vy=opp["v"] * math.sin(opp["theta"]),
                    radius=fp.radius_m,
                )
                for sgn in (-1.0, 1.0)
            ]
            sh = shield.filter(
                x=rb["x"], y=rb["y"], theta=rb["theta"], v=rb["v"], omega=rb["omega"],
                v_cmd=v_cmd, omega_cmd=w_cmd, obstacles=obs,
                wall_fn=lambda px, py, pth: mmap.wall_clearance(px, py, pth, fp),
                center_w=w_cmd,
                ref_heading_err_fn=lambda px, py, pth, _tx=tx, _ty=ty: wrap_pi(math.atan2(_ty - py, _tx - px) - pth),
            )
            cmds[rid] = (sh.v_cmd, sh.omega_cmd)

        prev = {rid: (st[rid]["x"], st[rid]["y"], st[rid]["theta"]) for rid in ("R0", "R1")}
        for rid in ("R0", "R1"):
            rb = st[rid]
            vc, wc = cmds[rid]
            rb["v"] = clip_val(rb["v"] + clip_val(vc - rb["v"], -dv_max, dv_max), 0.0, MAX_V_MPS)
            rb["omega"] = clip_val(rb["omega"] + clip_val(wc - rb["omega"], -dw_max, dw_max), -MAX_OMEGA_RADPS, MAX_OMEGA_RADPS)
            rb["x"] += rb["v"] * math.cos(rb["theta"]) * DT_MICRO
            rb["y"] += rb["v"] * math.sin(rb["theta"]) * DT_MICRO
            rb["theta"] = wrap_pi(rb["theta"] + rb["omega"] * DT_MICRO)

        for k in range(1, SUBSTEPS_DEFAULT + 1):
            al = k / float(SUBSTEPS_DEFAULT)
            p0 = (prev["R0"][0] + (st["R0"]["x"] - prev["R0"][0]) * al, prev["R0"][1] + (st["R0"]["y"] - prev["R0"][1]) * al, wrap_pi(prev["R0"][2] + wrap_pi(st["R0"]["theta"] - prev["R0"][2]) * al))
            p1 = (prev["R1"][0] + (st["R1"]["x"] - prev["R1"][0]) * al, prev["R1"][1] + (st["R1"]["y"] - prev["R1"][1]) * al, wrap_pi(prev["R1"][2] + wrap_pi(st["R1"]["theta"] - prev["R1"][2]) * al))
            if mmap.wall_clearance(*p0, fp) <= 0.0 or mmap.wall_clearance(*p1, fp) <= 0.0:
                wall_cols += 1
            if pair_robot_clearance(*p0, fp, *p1, fp) <= 0.0:
                peer_cols += 1
        t_s += DT_MICRO
        if st["R0"]["done"] and st["R1"]["done"]:
            break

    return {
        "bay": bay_stem,
        "policy": policy_mode,
        "both_completed": bool(st["R0"]["done"] and st["R1"]["done"]),
        "r0_done": st["R0"]["done"],
        "r1_done": st["R1"]["done"],
        "makespan_s": round(t_s, 2),
        "wall_collisions": wall_cols,
        "peer_collisions": peer_cols,
    }


def _audit_workshop_actual_controller(
    mmap: MetricMap,
    centerlines: dict[tuple[str, str], tuple[tuple[float, float], ...]],
) -> list[dict[str, Any]]:
    """P2.4: Isolate why actual `ExecutionAuditSim + m2_res_margin_selector` stalled on Workshop."""
    out: list[dict[str, Any]] = []

    def _make_spinturn_ctrl(poly_cache: dict[str, tuple[list[str], list[tuple[float, float]], int]]) -> Callable[[MultiRobotUnicycleSim, str], tuple[float, float]]:
        def _ctrl(sim: MultiRobotUnicycleSim, rid: str) -> tuple[float, float]:
            rb = sim.robots[rid]
            rn = list(rb.route_nodes)
            if not rn:
                return 0.0, 0.0
            cached = poly_cache.get(rid)
            if cached is None or cached[0] != rn:
                poly = expand_route_polyline(rn, sim.mmap, centerlines)
                poly_cache[rid] = (rn, poly, 0)
            _, poly, cur = poly_cache[rid]
            tx, ty, new_cur = advance_polyline_target(rb.x, rb.y, poly, cur, waypoint_tol_m=0.65, lookahead_m=1.40)
            poly_cache[rid] = (rn, poly, new_cur)
            err = wrap_pi(math.atan2(ty - rb.y, tx - rb.x) - rb.theta)
            if abs(err) > 0.65:
                return 0.0, clip_val(2.2 * err, -MAX_OMEGA_RADPS, MAX_OMEGA_RADPS)
            return clip_val(1.05 * math.cos(0.5 * err), 0.0, MAX_V_MPS), clip_val(1.8 * err, -MAX_OMEGA_RADPS, MAX_OMEGA_RADPS)
        return _ctrl

    for n_r, h_s, label_sfx in ((1, 120.0, "1R_SingleRobot"), (8, 150.0, "8R_Fleet")):
        for mode_name, upper_m, custom_fn, use_spinturn in (
            (f"Actual_M2_Primitives_{label_sfx}", "U0_Orig_CPSA", None, False),
            (f"Actual_SpinTurn_Poly_U1a_{label_sfx}", "U1a_EdgeSpan_Fix", u1a_plan_fn, True),
        ):
            sim = ExecutionAuditSim(
                mmap,
                upper_mode=upper_m,
                custom_plan_fn=custom_fn,
                record_telemetry=True,
                n_robots=n_r,
                n_tasks=max(4, n_r * 2),
                horizon_s=h_s,
                seed=6001,
                n_intruders=0,
                disturb_slow_prob=0.0,
            )
            poly_cache: dict[str, tuple[list[str], list[tuple[float, float]], int]] = {}
            ctrl = _make_spinturn_ctrl(poly_cache) if use_spinturn else m2_res_margin_selector
            res = sim.run_episode(ctrl, controller_name=mode_name)
            out.append({
                "mode": mode_name,
                "n_robots": n_r,
                "completed": int(res.completed_tasks),
                "total_tasks": int(res.n_tasks),
                "wait_ratio": float(res.wait_ratio),
                "shield_total": int(res.shield_interventions),
                "shield_wall": int(sim.shield_wall_events),
                "shield_peer": int(sim.shield_peer_events),
                "eta_drift_replans": int(sim.eta_drift_replans),
                "zero_collisions": bool(res.zero_collisions),
            })
            print(
                f"  [{mode_name:38s}] Comp={res.completed_tasks}/{res.n_tasks} Wait={res.wait_ratio:.3f} "
                f"Shield={res.shield_interventions} (W={sim.shield_wall_events}, P={sim.shield_peer_events}) "
                f"Drift={sim.eta_drift_replans} Safe={res.zero_collisions}",
                flush=True,
            )
    return out


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    sc = WorkshopScene.load()
    mmap = build_workshop_metric_map()
    centerlines = extract_workshop_centerlines(sc)
    fp = FootprintConfig(mode="capsule", radius_m=0.45, half_offset_m=0.15)

    static_audit = audit_static_envelope_clearances(mmap, fp)
    print(f"=== [P2.1] Static Workshop Envelope Audit: {static_audit} ===", flush=True)

    bays = sorted(nid[2:] for nid in mmap.network.nodes if nid.startswith("W_"))
    kin_modes = ("K0_Chord_FwdOnly", "K1_Polyline_FwdOnly", "K2_Polyline_SpinTurn", "K3_Polyline_Reversible")
    single_rows: list[dict[str, Any]] = []
    single_summary: dict[str, Any] = {}

    print("=== [P2.2] Single-Robot 12-Bay Reachability Matrix (K0..K3) ===", flush=True)
    for km in kin_modes:
        rows_k = [_simulate_single_bay_loop(mmap, centerlines, b, km) for b in bays]
        single_rows.extend(rows_k)
        ok_n = sum(1 for r in rows_k if r["completed_loop"] and r["wall_collisions"] == 0)
        agg = {
            "completed_bays": ok_n,
            "total_bays": len(bays),
            "avg_dur_s": round(sum(r["dur_s"] for r in rows_k) / len(rows_k), 2),
            "total_wall_cols": sum(r["wall_collisions"] for r in rows_k),
            "total_shield_hits": sum(r["shield_hits"] for r in rows_k),
            "total_shield_inf": sum(r["shield_infeasible"] for r in rows_k),
            "worst_clear_m": round(min(r["min_wall_clear_m"] for r in rows_k), 4),
        }
        single_summary[km] = agg
        print(
            f"  [{km:24s}] Done={ok_n}/{len(bays)} AvgDur={agg['avg_dur_s']:.2f}s "
            f"WallCol={agg['total_wall_cols']} ShieldHits={agg['total_shield_hits']} "
            f"(Inf={agg['total_shield_inf']}) MinClr={agg['worst_clear_m']:.3f}m",
            flush=True,
        )

    print("=== [P2.3] Two-Robot Bay Contention Micro-Tests ===", flush=True)
    two_rows: list[dict[str, Any]] = []
    two_summary: dict[str, Any] = {}
    for pm in ("B0_NoLock_BackOutThruSpur", "B1_ExitBypass_NoLock", "B2_AtomicSpurLock_ExitBypass"):
        rows_p = [_simulate_two_robot_bay_contention(mmap, centerlines, b, pm) for b in bays[:6]]
        two_rows.extend(rows_p)
        ok_n = sum(1 for r in rows_p if r["both_completed"] and r["wall_collisions"] == 0 and r["peer_collisions"] == 0)
        two_summary[pm] = {
            "both_completed_cases": ok_n,
            "total_cases": len(rows_p),
            "avg_ms": round(sum(r["makespan_s"] for r in rows_p) / len(rows_p), 2),
            "wall_cols": sum(r["wall_collisions"] for r in rows_p),
            "peer_cols": sum(r["peer_collisions"] for r in rows_p),
        }
        print(
            f"  [{pm:28s}] BothDone={ok_n}/{len(rows_p)} AvgMS={two_summary[pm]['avg_ms']:.2f}s "
            f"WallCol={two_summary[pm]['wall_cols']} PeerCol={two_summary[pm]['peer_cols']}",
            flush=True,
        )

    print("=== [P2.4] Actual ExecutionAuditSim Workshop Diagnostic (m2_res_margin_selector vs Polyline_SpinTurn) ===", flush=True)
    actual_rows = _audit_workshop_actual_controller(mmap, centerlines)

    payload = {
        "wall_s": round(time.perf_counter() - t0, 2),
        "static_audit": static_audit,
        "single_bay_summary": single_summary,
        "two_robot_summary": two_summary,
        "actual_controller_diagnostic": actual_rows,
        "single_bay_details": single_rows,
        "two_robot_details": two_rows,
    }
    (OUT_DIR / "p2_reachability_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# P2: 铁路货车检修车间工位-支路物理可达性专项审计报告",
        "",
        f"> 运行耗时: `{payload['wall_s']:.2f} s` · 胶囊尺寸 `1.20m × 0.90m` (`r=0.45m, ±0.15m`) · `BrakingInvariantShield` (`hard=0.18m, wall=0.03m`)。",
        "",
        "## 一、静态几何与错车包络校核",
        "",
        f"- 工位支路节点 (`W/D/Q/R`, `width=2.2m`) 最小旋转净空: **`{static_audit['min_spur_node_clearance_m']} m`** (`> 0.03 m`，单车物理旋转几何可行)",
        f"- 旁路回程折角 (`{static_audit['worst_wr_bypass']}`) 最小墙体净空: **`{static_audit['worst_wr_bypass_corner_clearance_m']} m`**",
        f"- 窄支路 (`2.2m`) 双车并排剩余总间隙: **`{static_audit['two_robot_side_by_side_total_gap_2p2m_corridor_m']} m`** (满足 `>= 0.24 m` 错车底线: **`{static_audit['side_by_side_2p2m_meets_shield_0p18m']}`**；仅 `3.0m` 主干道可并排错车 `{static_audit['two_robot_side_by_side_total_gap_3p0m_corridor_m']} m`)",
        "",
        "## 二、单车 12 工位闭环进出对比（`K0–K3` 归因）",
        "",
        "| 运动/跟踪模式 | 闭环通过工位数 | 平均单工位耗时 (s) | 墙体碰撞步 | 安全盾触发数 (不可行) | 最小墙距 (m) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for km, agg in single_summary.items():
        md.append(
            f"| `{km}` | {agg['completed_bays']}/{agg['total_bays']} | {agg['avg_dur_s']:.2f} | "
            f"{agg['total_wall_cols']} | {agg['total_shield_hits']} ({agg['total_shield_inf']}) | {agg['worst_clear_m']:.3f} |"
        )
    md.extend([
        "",
        "## 三、双车同工位对向争用微测试（前 6 工位）",
        "",
        "| 支路协调策略 | 双车零撞全部完成数 | 平均 Makespan (s) | 墙撞 | 车撞 |",
        "|---|---:|---:|---:|---:|",
    ])
    for pm, agg in two_summary.items():
        md.append(
            f"| `{pm}` | {agg['both_completed_cases']}/{agg['total_cases']} | {agg['avg_ms']:.2f} | "
            f"{agg['wall_cols']} | {agg['peer_cols']} |"
        )
    md.extend([
        "",
        "## 四、真实 `ExecutionAuditSim` 控制器根因隔离（`m2_res_margin_selector` vs `SpinTurn + Polyline`）",
        "",
        "| 诊断模式 | 车数 | 完工数 | WaitRatio | Shield 触发 (墙 / 车) | Drift 重规划 | ZeroCol |",
        "|---|---:|---:|---:|---:|---:|:---:|",
    ])
    for ar in actual_rows:
        md.append(
            f"| `{ar['mode']}` | {ar['n_robots']} | {ar['completed']}/{ar['total_tasks']} | "
            f"{ar['wait_ratio']:.3f} | {ar['shield_total']} ({ar['shield_wall']} / {ar['shield_peer']}) | "
            f"{ar['eta_drift_replans']} | `{ar['zero_collisions']}` |"
        )
    (OUT_DIR / "p2_reachability_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved P2 report -> {OUT_DIR / 'p2_reachability_report.md'}", flush=True)


if __name__ == "__main__":
    main()
