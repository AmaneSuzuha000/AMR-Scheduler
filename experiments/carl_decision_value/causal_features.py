"""Task 4 Shared Primitives: Zero-Leak Incremental Causal Feature Hierarchy (`F0 -> F4`).

All extracted features obey strict online causality at decision time `t_s`:
  - Only robots/intruders within 9.0 m and clear LOS (when `occluded_los=True`)
  - Only lagged/dropout-filtered `sim.get_reservation_view()`
  - Zero peeking at `pending` future tasks, hidden RNG state, or real downstream delays
"""

from __future__ import annotations

import math
import pathlib
import sys
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.cpsa_physical_migration.p3_1_recovery_executor import P3_1_PhysicalRecoverySim
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO

FEATURE_GROUPS: dict[str, tuple[str, ...]] = {
    "F0": (
        "ego_v", "ego_abs_w", "stall_s", "d_blk_m", "rem_dist_m",
        "vis_intr_near", "vis_intr_min_dist", "vis_stalled_peers",
    ),
    "F1": (
        "ego_v", "ego_abs_w", "stall_s", "d_blk_m", "rem_dist_m",
        "vis_intr_near", "vis_intr_min_dist", "vis_stalled_peers",
        "lagged_res_conflicts_blk", "ego_eta_slack_s", "peer_wait_v_deficit", "min_vis_peer_dist",
    ),
    "F2": (
        "ego_v", "ego_abs_w", "stall_s", "d_blk_m", "rem_dist_m",
        "vis_intr_near", "vis_intr_min_dist", "vis_stalled_peers",
        "lagged_res_conflicts_blk", "ego_eta_slack_s", "peer_wait_v_deficit", "min_vis_peer_dist",
        "cone_conflicts_15s", "cone_affected_peers_30s", "block_chain_depth", "downstream_stalled_hops",
    ),
    "F3": (
        "ego_v", "ego_abs_w", "stall_s", "d_blk_m", "rem_dist_m",
        "vis_intr_near", "vis_intr_min_dist", "vis_stalled_peers",
        "lagged_res_conflicts_blk", "ego_eta_slack_s", "peer_wait_v_deficit", "min_vis_peer_dist",
        "cone_conflicts_15s", "cone_affected_peers_30s", "block_chain_depth", "downstream_stalled_hops",
        "ego_in_bay_spur", "ego_loaded", "peer_loaded_ratio", "blk_cap1_throat",
        "detour_alt_deg", "sidestep_free_deg",
    ),
    "F4": (
        "ego_v", "ego_abs_w", "stall_s", "d_blk_m", "rem_dist_m",
        "vis_intr_near", "vis_intr_min_dist", "vis_stalled_peers",
        "lagged_res_conflicts_blk", "ego_eta_slack_s", "peer_wait_v_deficit", "min_vis_peer_dist",
        "cone_conflicts_15s", "cone_affected_peers_30s", "block_chain_depth", "downstream_stalled_hops",
        "ego_in_bay_spur", "ego_loaded", "peer_loaded_ratio", "blk_cap1_throat",
        "detour_alt_deg", "sidestep_free_deg",
        "time_since_last_rec_s", "vis_fleet_wait_frac", "ego_drift_rate", "lag_view_coverage", "time_rem_frac",
    ),
    "F2P": (
        "ego_v", "ego_abs_w", "stall_s", "d_blk_m", "rem_dist_m",
        "vis_intr_near", "vis_intr_min_dist", "vis_stalled_peers",
        "lagged_res_conflicts_blk", "ego_eta_slack_s", "peer_wait_v_deficit", "min_vis_peer_dist",
        "cone_conflicts_15s", "cone_affected_peers_30s", "block_chain_depth", "downstream_stalled_hops",
        "is_proactive_window", "ego_in_bay_spur", "detour_alt_deg",
    ),
    "F2W": (
        "ego_v", "ego_abs_w", "stall_s", "d_blk_m", "rem_dist_m",
        "vis_intr_near", "vis_intr_min_dist", "vis_stalled_peers",
        "lagged_res_conflicts_blk", "ego_eta_slack_s", "peer_wait_v_deficit", "min_vis_peer_dist",
        "cone_conflicts_15s", "cone_affected_peers_30s", "block_chain_depth", "downstream_stalled_hops",
        "is_proactive_window", "ego_in_bay_spur", "detour_alt_deg",
        "braking_headway_s", "cap_norm_slack", "w_k_keep_s", "w_k_shift_s", "w_k_reorder_s",
        "w_k_reroute_s", "w_k_cooperate_s", "n_legal_non_keep", "consec_keep_no_progress",
        "net_progress_per_keep_m", "pdg_in_wait_cycle", "pdg_cycle_exit_free_deg",
    ),
}


def extract_causal_feature_dict(
    sim: P3_1_PhysicalRecoverySim,
    rid: str,
    blk_nd: str,
    peers: list[str],
    intr_near: bool,
    *,
    tracker: Any = None,
    include_action_windows: bool = False,
) -> dict[str, float]:
    """Compute complete F4 causal observable dictionary at decision instant `t_s`."""
    rb = sim.robots[rid]
    net = sim.mmap.network
    n_blk = net.node(blk_nd)
    d_blk = float(math.hypot(n_blk.x - rb.x, n_blk.y - rb.y))
    rem_m = float(sim.remaining_route_dist_m(rb))
    stall_s = float(sim._stall_ticks.get(rid, 0)) * DT_MICRO

    # Visible intruders within 9.0 m + LOS
    vis_intr_d = 10.0
    for intr in sim.intruders:
        di = float(math.hypot(intr.x - rb.x, intr.y - rb.y))
        if di <= 9.0 and (not sim.occluded_los or sim.mmap.has_line_of_sight(rb.x, rb.y, intr.x, intr.y)):
            if di < vis_intr_d:
                vis_intr_d = di

    # Visible peers within 9.0 m + LOS
    vis_peers: list[str] = []
    min_p_d = 10.0
    vis_wait_cnt = 0
    for oid in sim.robot_ids:
        if oid == rid:
            continue
        orb = sim.robots[oid]
        dp = float(math.hypot(orb.x - rb.x, orb.y - rb.y))
        if dp <= 9.0 and (not sim.occluded_los or sim.mmap.has_line_of_sight(rb.x, rb.y, orb.x, orb.y)):
            vis_peers.append(oid)
            if dp < min_p_d:
                min_p_d = dp
            if orb.v < 0.15:
                vis_wait_cnt += 1

    # F1: Causal lagged reservation view (never peeks exact internal future res_table past lag/dropout!)
    lag_view = sim.get_reservation_view()
    now_tick = int(sim.macro_tick)
    t_s_list = sim._route_times_sec.get(rid, ())
    plan_t_cur = float(t_s_list[rb.route_idx]) if (t_s_list and rb.route_idx < len(t_s_list)) else float(sim.t_s)
    slack_s = float(sim.t_s - plan_t_cur)

    blk_conf_cnt = 0
    for oid, segs in lag_view.items():
        if oid == rid:
            continue
        for nd, t_en, t_ex, _prio in segs:
            if nd == blk_nd and t_ex >= now_tick and t_en <= now_tick + 6:
                blk_conf_cnt += 1
                break

    peer_v_def = float(sum(max(0.0, 1.0 - sim.robots[p].v) for p in peers) / max(1, len(peers))) if peers else 0.0

    # F2: Causal propagation cone along ego upcoming corridor
    upcoming = tuple(rb.route_nodes[rb.route_idx : rb.route_idx + 4]) if rb.route_nodes else (rb.cur_node,)
    up_set = set(upcoming)
    ticks_15 = max(2, int(round(15.0 / max(0.5, sim.mmap.macro_step_s))))
    ticks_30 = max(4, int(round(30.0 / max(0.5, sim.mmap.macro_step_s))))
    cone_15 = 0
    aff_peers_30: set[str] = set()
    for oid, segs in lag_view.items():
        if oid == rid:
            continue
        hit15 = False
        hit30 = False
        for nd, t_en, t_ex, _prio in segs:
            if nd in up_set:
                if t_ex >= now_tick and t_en <= now_tick + ticks_15:
                    hit15 = True
                if t_ex >= now_tick and t_en <= now_tick + ticks_30:
                    hit30 = True
        if hit15:
            cone_15 += 1
        if hit30:
            aff_peers_30.add(oid)

    # Blockage dependency depth across visible stalled peers
    chain_depth = 1 if peers else 0
    vis_set = set(vis_peers)
    for pid in peers:
        prb = sim.robots[pid]
        if prb.route_nodes and prb.route_idx + 1 < len(prb.route_nodes):
            pnxt = prb.route_nodes[prb.route_idx + 1]
            for oid in vis_set:
                if oid != rid and oid != pid and sim.robots[oid].cur_node == pnxt and sim.robots[oid].v < 0.2:
                    chain_depth = 2
                    break
            if chain_depth >= 2:
                break
    ds_stalled_hops = sum(1 for p in peers if sim.robots[p].cur_node in up_set)

    # F3: Physical commitments, capacities & candidate detour properties
    in_bay = 1.0 if rb.cur_node in sim._node_to_spur else 0.0
    loaded = 1.0 if rb.phase == "to_dropoff" else 0.0
    peer_loaded = float(sum(1 for p in peers if sim.robots[p].phase == "to_dropoff") / max(1, len(peers))) if peers else 0.0
    edge_cap = net.edge(rb.cur_node, blk_nd).capacity if net.has_edge(rb.cur_node, blk_nd) else n_blk.capacity
    cap1_throat = 1.0 if (n_blk.capacity <= 1 or edge_cap <= 1) else 0.0

    peer_nodes = {sim.robots[p].cur_node for p in peers}
    detour_alt = sum(1 for e in net.out_edges(rb.cur_node) if e.dst != blk_nd and e.dst not in peer_nodes)
    sidestep_deg = sum(
        1 for e in net.out_edges(rb.cur_node)
        if e.dst != blk_nd and e.dst not in peer_nodes and (e.dst not in sim._node_to_spur or not e.dst.startswith(("D_", "W_")))
    )

    # F4: Rolling history & causal uncertainty
    t_since_rec = min(60.0, float(sim.t_s - sim._last_recovery_t_s.get(rid, -60.0)))
    vis_wait_frac = float(vis_wait_cnt / max(1, len(vis_peers)))
    drift_rate = float(getattr(sim, "eta_drift_replans", 0)) / max(1.0, float(sim.n_robots))
    lag_cov = float(len(lag_view)) / max(1.0, float(sim.n_robots))
    time_rem = max(0.0, 1.0 - float(sim.t_s) / max(1.0, float(sim.horizon_s)))

    out_d = {
        "ego_v": round(float(rb.v), 4),
        "ego_abs_w": round(float(abs(rb.omega)), 4),
        "stall_s": round(stall_s, 3),
        "d_blk_m": round(d_blk, 4),
        "rem_dist_m": round(rem_m, 4),
        "vis_intr_near": 1.0 if intr_near else 0.0,
        "vis_intr_min_dist": round(vis_intr_d, 4),
        "vis_stalled_peers": float(len(peers)),
        "lagged_res_conflicts_blk": float(blk_conf_cnt),
        "ego_eta_slack_s": round(slack_s, 3),
        "peer_wait_v_deficit": round(peer_v_def, 4),
        "min_vis_peer_dist": round(min_p_d, 4),
        "cone_conflicts_15s": float(cone_15),
        "cone_affected_peers_30s": float(len(aff_peers_30)),
        "block_chain_depth": float(chain_depth),
        "downstream_stalled_hops": float(ds_stalled_hops),
        "ego_in_bay_spur": in_bay,
        "ego_loaded": loaded,
        "peer_loaded_ratio": round(peer_loaded, 4),
        "blk_cap1_throat": cap1_throat,
        "detour_alt_deg": float(detour_alt),
        "sidestep_free_deg": float(sidestep_deg),
        "is_proactive_window": 1.0 if stall_s < (sim.rec_cfg.stall_trigger_s - 0.1) else 0.0,
        "time_since_last_rec_s": round(t_since_rec, 3),
        "vis_fleet_wait_frac": round(vis_wait_frac, 4),
        "ego_drift_rate": round(drift_rate, 4),
        "lag_view_coverage": round(lag_cov, 4),
        "time_rem_frac": round(time_rem, 4),
    }
    if include_action_windows or tracker is not None:
        from experiments.carl_decision_value.action_recovery_window import compute_action_recovery_windows
        out_d.update(compute_action_recovery_windows(sim, rid, blk_nd, peers, out_d, tracker=tracker))
    return out_d


def vectorize_features(feat_dict: dict[str, float], tier: str) -> list[float]:
    """Return ordered float vector for feature tier `F0`..`F4` or `F2P`."""
    return [float(feat_dict.get(k, 0.0)) for k in FEATURE_GROUPS[tier]]
