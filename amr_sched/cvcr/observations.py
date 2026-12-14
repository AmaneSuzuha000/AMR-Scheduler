"""Causal observation, mask, and trigger helpers for the retained CVCR portfolios.

The feature order and thresholds come from the pre-slim CVCR controllers.
"""

from __future__ import annotations

from typing import Any, Optional

import numpy as np

# Positions in the archived V12 observation used by the V16 context router.
V12_CONFLICT_WAIT_RATE_INDEX = 9
V12_DETOUR_DELTA_P90_INDEX = 41


EXPERT_V7_SPECS: tuple[tuple[Optional[str], float, str], ...] = (
    (None, 0.0, "KEEP"),
    ("V7_E1_FAST_RESCUE", 20.0, "V7_E1_FAST_RESCUE_20MS"),
    ("V7_E2_CRIT_PROD_CI", 50.0, "V7_E2_CRIT_PROD_CI_50MS"),
    ("V7_E3_JOINT_CI_HYS", 50.0, "V7_E3_JOINT_CI_HYS_50MS"),
    ("V7_E3_JOINT_CI_HYS", 100.0, "V7_E3_JOINT_CI_HYS_100MS"),
    ("V7_E4_PACER_CI", 50.0, "V7_E4_PACER_CI_50MS"),
    ("V7_E5_AGGRESSIVE_CI", 50.0, "V7_E5_AGGRESSIVE_CI_50MS"),
    ("V7_E5_AGGRESSIVE_CI", 100.0, "V7_E5_AGGRESSIVE_CI_100MS"),
    ("V7_E6_BALANCE_KM", 100.0, "V7_E6_BALANCE_KM_100MS"),
)


EXPERT_V10_SPECS: list[tuple[Optional[str], float, str]] = [
    (None, 0.0, "KEEP"),
    ("V10_E1_FAST_RESCUE", 20.0, "V10_E1_FAST_RESCUE_20MS"),
    ("V10_E2_CRIT_PROD_CI", 50.0, "V10_E2_CRIT_PROD_CI_50MS"),
    ("V10_E3_JOINT_PC_HYS", 50.0, "V10_E3_JOINT_PC_HYS_50MS"),
    ("V10_E7_COND_CPSAT", 50.0, "V10_E7_COND_CPSAT_50MS"),
    ("V10_E4_LTM_GUIDE_CI", 50.0, "V10_E4_LTM_GUIDE_CI_50MS"),
    ("V10_E5_AGGRESSIVE_GUIDE", 100.0, "V10_E5_AGGRESSIVE_GUIDE_100MS"),
    ("V10_E6_BALANCE_KM_LRHO", 100.0, "V10_E6_BALANCE_KM_LRHO_100MS"),
    ("V10_E7_COND_CPSAT", 100.0, "V10_E7_COND_CPSAT_100MS"),
]


def compute_expert_action_mask(
    sim: Any,
    last_replan_tick: int,
) -> np.ndarray:
    """Compute strictly causal 9-action legal mask for Multi-Expert Portfolio."""
    mask = np.ones(len(EXPERT_V7_SPECS), dtype=np.int8)
    tick = int(getattr(sim, "_step_cursor", 0))

    def _task_stat(t: Any) -> str:
        s = getattr(t, "status", "")
        return getattr(s, "value", str(s)).lower()

    active_visible = [
        t for t in sim.tasks
        if t.release_step <= tick
        and not getattr(t, "hidden_until_release", False)
        and _task_stat(t) not in ("completed", "failed")
    ]
    if not active_visible or (tick == last_replan_tick and tick > 0):
        mask[1:] = 0
    return mask


def compute_macro_state(
    sim: Any,
    tracker: Any,
    last_replan_tick: int,
    recent_conflict_ticks: int = 0,
    window_steps: int = 10,
) -> np.ndarray:
    """Compute normalized 12-dimensional continuous macro state vector.

    Strict causal observability: ignores future/hidden unreleased tasks across every feature.
    """
    tick = int(sim._step_cursor)
    max_steps = max(1, getattr(sim.config, "max_steps", 1000))
    n_agvs = max(1, len(sim.agvs))

    def _task_stat(t: Any) -> str:
        s = getattr(t, "status", "")
        return getattr(s, "value", str(s)).lower()

    def _agv_stat(a: Any) -> str:
        s = getattr(a, "state", "")
        return getattr(s, "value", str(s)).lower()

    visible_tasks = [
        t for t in sim.tasks
        if t.release_step <= tick and not getattr(t, "hidden_until_release", False)
    ]
    active_visible_tasks = [
        t for t in visible_tasks if _task_stat(t) not in ("completed", "failed")
    ]
    n_vis = max(1, len(visible_tasks))

    # 1. Fleet utilization
    busy_agvs = sum(1 for a in sim.agvs if _agv_stat(a) in ("to_pickup", "loading", "to_dropoff", "unloading"))
    fleet_util = float(busy_agvs) / n_agvs

    # 2. Bottleneck edge load (vehicle-ID-invariant over _transit.values())
    edge_counts: dict[tuple[str, str], int] = {}
    transit_map = getattr(sim, "_transit", {})
    transit_vals = transit_map.values() if isinstance(transit_map, dict) else transit_map
    transit_agvs = set(transit_map.keys()) if isinstance(transit_map, dict) else set()
    for tr in transit_vals:
        if len(tr) >= 2:
            edge = (str(tr[0]), str(tr[1]))
            edge_counts[edge] = edge_counts.get(edge, 0) + 1
    for a in sim.agvs:
        if a.agv_id not in transit_agvs and a.cur_node and a.route:
            edge = (str(a.cur_node), str(a.route[0]))
            edge_counts[edge] = edge_counts.get(edge, 0) + 1
    max_edge_load = 0.0
    for edge, count in edge_counts.items():
        cap = float(sim.network.edge_capacity(edge[0], edge[1])) if hasattr(sim.network, "edge_capacity") else 1.0
        cap = max(1.0, cap)
        max_edge_load = max(max_edge_load, count / cap)
    bottleneck_load = min(2.0, max_edge_load)

    # 3. Committed ratio (visible tasks in progress or non-reassignable)
    assigned_tasks = [t for t in active_visible_tasks if t.assigned_agv is not None]
    committed_tasks = [t for t in assigned_tasks if _task_stat(t) in ("picked", "delivering")]
    committed_ratio = float(len(committed_tasks)) / max(1, len(assigned_tasks))

    # 4 & 5. Slack ratios (visible active tasks only)
    slacks: list[float] = []
    for t in active_visible_tasks:
        if t.due_step is not None:
            rem_time = max(1.0, float(t.due_step - tick))
            est_rem = 20.0
            if t.assigned_agv is not None:
                for a in sim.agvs:
                    if a.agv_id == t.assigned_agv:
                        est_rem = max(1.0, float(a.remaining_job_steps))
                        break
            slack_ratio = rem_time / est_rem
            slacks.append(float(np.clip(slack_ratio, -2.0, 5.0) / 5.0))
    mean_slack = float(np.mean(slacks)) if slacks else 1.0
    min_slack = float(np.min(slacks)) if slacks else 1.0

    # 6. Physical active faulted AGV ratio & Event 1 pre-pickup indicator
    faulted_set = getattr(sim, "_faulted_agvs", set())
    active_faulted_agvs = sum(
        1 for a in sim.agvs
        if (a.agv_id in faulted_set or getattr(a, "faulted", False) or _agv_stat(a) == "faulted")
        and any(
            t.assigned_agv == a.agv_id and _task_stat(t) not in ("completed", "failed")
            for t in visible_tasks
        )
    )
    has_open_fault = any(
        _task_stat(t) == "assigned"
        and t.assigned_agv in faulted_set
        and tick >= getattr(t, "secondary_window_open_step", 0)
        for t in active_visible_tasks
    )
    faulted_ratio = 1.0 if has_open_fault else float(active_faulted_agvs) / n_agvs

    # 7. Urgent pending / open kitting bottleneck indicator (visible tasks only)
    urgent_pending = sum(
        1 for t in active_visible_tasks
        if (
            _task_stat(t) in ("pending", "unassigned")
            and (
                getattr(t, "is_urgent", False)
                or str(getattr(t, "priority", "")).lower() in ("urgent", "1", "taskpriority.urgent")
            )
        )
        or (
            _task_stat(t) in ("pending", "unassigned", "assigned")
            and getattr(t, "kitting_bottleneck_active", False)
        )
    )
    has_open_kitting = any(
        _task_stat(t) in ("pending", "unassigned", "assigned")
        and getattr(t, "kitting_bottleneck_active", False)
        and int(getattr(t, "adjustable_window_steps", 0)) > 0
        for t in active_visible_tasks
    )
    urgent_ratio = 1.0 if has_open_kitting else float(urgent_pending) / n_vis

    # 8. Time since last replan
    time_since_replan = min(100.0, float(tick - last_replan_tick)) / 100.0

    # 9. Starvation gap, Last-Adjustable-Window & Kitting-Bottleneck signals
    starvation_sum = 0.0
    ops = getattr(tracker, "operations", [])
    if ops:
        for op in ops:
            if not op.started:
                kit_tasks = [sim._task_by_id.get(tid) for tid in op.kit_task_ids if tid in sim._task_by_id]
                all_delivered = bool(kit_tasks and all(_task_stat(t) == "completed" for t in kit_tasks))
                if all_delivered:
                    starvation_sum += 0.2
    # Add unpicked faulted-robot tasks (+6.0) and open-window kitting bottleneck tasks (+3.0)
    open_windows: list[int] = []
    for t in active_visible_tasks:
        st_t = _task_stat(t)
        if (
            st_t == "assigned"
            and t.assigned_agv in faulted_set
            and tick >= getattr(t, "secondary_window_open_step", 0)
        ):
            starvation_sum += 6.0
            open_windows.append(int(getattr(t, "adjustable_window_steps", 6)))
        elif st_t in ("pending", "unassigned", "assigned") and getattr(t, "kitting_bottleneck_active", False):
            w_t = int(getattr(t, "adjustable_window_steps", 3))
            if w_t > 0:
                starvation_sum += 3.0
                open_windows.append(w_t)
    starvation_gap = min(2.0, starvation_sum / max(1, len(ops)))

    # 10. Conflict wait rate (captures both BLOCKED/PARKING and LOADING leg-2 planner stalls)
    blocked_since = getattr(sim, "_blocked_since", {})
    currently_waiting = sum(
        1 for a in sim.agvs
        if a.agv_id not in faulted_set
        and not getattr(a, "faulted", False)
        and (a.agv_id in blocked_since or _agv_stat(a) in ("blocked", "parking"))
    )
    conflict_wait_rate = min(
        1.0,
        max(
            float(currently_waiting) / n_agvs,
            float(recent_conflict_ticks) / max(1, window_steps * n_agvs),
        ),
    )

    # 11. Unassigned task ratio & normalized adjustable window margin during active disturbance
    unassigned = sum(
        1 for t in active_visible_tasks
        if _task_stat(t) in ("pending", "unassigned") or t.assigned_agv is None
    )
    unassigned_ratio = float(unassigned) / n_vis
    if open_windows:
        window_norm = min(1.0, float(max(open_windows)) / 10.0)
        unassigned_ratio = min(1.0, unassigned_ratio + 0.5 * window_norm)

    # 12. Progress ratio
    progress_ratio = min(1.0, float(tick) / max_steps)

    state = np.array(
        [
            fleet_util,
            bottleneck_load,
            committed_ratio,
            mean_slack,
            min_slack,
            faulted_ratio,
            urgent_ratio,
            time_since_replan,
            starvation_gap,
            conflict_wait_rate,
            unassigned_ratio,
            progress_ratio,
        ],
        dtype=np.float32,
    )
    return state


def compute_anytime_state(
    sim: Any,
    tracker: Any,
    base_obs: Optional[np.ndarray] = None,
    *,
    last_replan_tick: int = -999,
    recent_conflict_ticks: int = 0,
    decision_logs: Optional[list[dict[str, Any]]] = None,
) -> np.ndarray:
    """Extend the 12-D macro state with 10 search-feedback and urgency signals."""
    if base_obs is None:
        base_obs = compute_macro_state(
            sim,
            tracker,
            last_replan_tick=last_replan_tick,
            recent_conflict_ticks=recent_conflict_ticks,
        )

    def _tstat(t: Any) -> str:
        s = getattr(t, "status", "")
        return getattr(s, "value", str(s)).lower()

    tick = int(getattr(sim, "_step_cursor", 0))
    faulted_set = set(getattr(sim, "_faulted_agvs", set()))
    active_vis = [
        t for t in sim.tasks
        if t.release_step <= tick
        and not getattr(t, "hidden_until_release", False)
        and _tstat(t) not in ("completed", "failed")
    ]

    has_unrescued_fault = 1.0 if any(
        t.assigned_agv in faulted_set
        and _tstat(t) in ("pending", "unassigned", "assigned")
        and tick >= getattr(t, "secondary_window_open_step", 0)
        for t in active_vis
    ) else 0.0
    has_urgent_unassigned = 1.0 if any(
        _tstat(t) in ("pending", "unassigned")
        and (getattr(t, "is_urgent", False) or str(getattr(t, "priority", "")).lower() in ("urgent", "1", "taskpriority.urgent"))
        for t in active_vis
    ) else 0.0

    if tracker is not None and getattr(tracker, "operations", None):
        n_ops = max(1, len(tracker.operations))
        unstarted_ops_ratio = float(sum(1 for op in tracker.operations if not op.started)) / n_ops
    else:
        unstarted_ops_ratio = 0.0

    healthy_ids = [
        a.agv_id for a in sim.agvs
        if a.agv_id not in faulted_set and not getattr(a, "faulted", False)
    ]
    if healthy_ids and active_vis:
        counts = {aid: 0 for aid in healthy_ids}
        for t in active_vis:
            if t.assigned_agv in counts:
                counts[t.assigned_agv] += 1
        vals = list(counts.values())
        load_imbalance_norm = float(max(vals) - min(vals)) / max(1.0, float(len(active_vis)))
    else:
        load_imbalance_norm = 0.0

    last_log = decision_logs[-1] if decision_logs else None
    if last_log is not None:
        last_improved_norm = float(np.clip(float(last_log.get("improved_delta", 0.0)) / 200.0, 0.0, 1.0))
        last_churn_norm = float(np.clip(float(last_log.get("step_churn", 0)) / 6.0, 0.0, 1.0))
        last_expired_flag = 1.0 if bool(last_log.get("window_expired", False)) else 0.0
    else:
        last_improved_norm = 0.0
        last_churn_norm = 0.0
        last_expired_flag = 0.0

    active_backlog_density = float(np.clip(float(len(active_vis)) / max(1.0, 3.0 * len(sim.agvs)), 0.0, 1.0))

    aisle_nodes = [
        n for n in getattr(sim.network, "nodes", {}).values()
        if str(getattr(getattr(n, "kind", None), "value", getattr(n, "kind", ""))).lower() == "aisle"
    ]
    if aisle_nodes and hasattr(sim.network, "out_edges"):
        mean_deg = float(np.mean([len(sim.network.out_edges(n.node_id)) for n in aisle_nodes]))
        aisle_degree_norm = float(np.clip(mean_deg / 5.0, 0.0, 1.0))
    else:
        aisle_degree_norm = 0.0

    due_terms = [
        float(np.clip((float(tick) + 12.0 - float(t.due_step)) / 40.0, 0.0, 1.0))
        for t in active_vis
        if t.due_step is not None
    ]
    due_pressure_norm = float(np.mean(due_terms)) if due_terms else 0.0

    extra = np.array(
        [
            unstarted_ops_ratio,
            float(np.clip(load_imbalance_norm, 0.0, 1.0)),
            last_improved_norm,
            last_churn_norm,
            last_expired_flag,
            active_backlog_density,
            has_unrescued_fault,
            has_urgent_unassigned,
            aisle_degree_norm,
            due_pressure_norm,
        ],
        dtype=np.float32,
    )
    return np.concatenate([np.asarray(base_obs, dtype=np.float32), extra]).astype(np.float32)


def compute_expert_state(
    sim: Any,
    tracker: Any,
    base_obs: Optional[np.ndarray] = None,
    *,
    last_replan_tick: int = -999,
    recent_conflict_ticks: int = 0,
    decision_logs: Optional[list[dict[str, Any]]] = None,
) -> np.ndarray:
    """Compute 24-D Multi-Expert SMDP state adding strictly causal layout & flexibility signals."""
    obs22 = compute_anytime_state(
        sim,
        tracker,
        base_obs,
        last_replan_tick=last_replan_tick,
        recent_conflict_ticks=recent_conflict_ticks,
        decision_logs=decision_logs,
    )
    n_nodes = len(getattr(getattr(sim, "network", None), "nodes", {}))
    n_nodes_norm = float(np.clip(float(n_nodes) / 80.0, 0.0, 1.0))

    ops = getattr(tracker, "operations", []) if tracker is not None else []
    unstarted = [op for op in ops if not getattr(op, "started", False)]
    if unstarted:
        flex_cnt = sum(
            1
            for op in unstarted
            if len(getattr(op, "eligible_bays", ())) > 1 or len(getattr(op, "eligible_crews", ())) > 1
        )
        bay_crew_flex_ratio = float(flex_cnt) / float(len(unstarted))
    else:
        bay_crew_flex_ratio = 0.0

    extra2 = np.array([n_nodes_norm, bay_crew_flex_ratio], dtype=np.float32)
    return np.concatenate([obs22, extra2]).astype(np.float32)


def compute_expert_v6_state(
    sim: Any,
    tracker: Any,
    base_obs: Optional[np.ndarray] = None,
    *,
    last_replan_tick: int = -999,
    recent_conflict_ticks: int = 0,
    decision_logs: Optional[list[dict[str, Any]]] = None,
) -> np.ndarray:
    """Compute strictly causal 26-D V6 Multi-Expert state adding split-kitting & bay contention."""
    obs24 = compute_expert_state(
        sim,
        tracker,
        base_obs,
        last_replan_tick=last_replan_tick,
        recent_conflict_ticks=recent_conflict_ticks,
        decision_logs=decision_logs,
    )
    ops = getattr(tracker, "operations", []) if tracker is not None else []
    unstarted = [op for op in ops if not getattr(op, "started", False)]
    task_map = {t.task_id: t for t in getattr(sim, "tasks", [])}

    split_cnt = 0
    bay_loads: dict[str, int] = {}
    for op in unstarted:
        bid = getattr(op, "bay_id", "")
        bay_loads[bid] = bay_loads.get(bid, 0) + 1
        agvs: set[str] = set()
        pending_kits = 0
        for tid in getattr(op, "kit_task_ids", ()):
            t = task_map.get(tid)
            if t is None:
                continue
            st = getattr(getattr(t, "status", ""), "value", str(getattr(t, "status", ""))).lower()
            if st not in ("completed", "failed"):
                pending_kits += 1
                if getattr(t, "assigned_agv", None):
                    agvs.add(t.assigned_agv)
        if pending_kits >= 2 and len(agvs) >= 2:
            split_cnt += 1

    split_kit_ratio = float(split_cnt) / float(len(unstarted)) if unstarted else 0.0
    max_bay_q = max(bay_loads.values(), default=0)
    bay_contention_norm = float(np.clip(float(max_bay_q) / 6.0, 0.0, 1.0))

    extra2 = np.array([split_kit_ratio, bay_contention_norm], dtype=np.float32)
    return np.concatenate([obs24, extra2]).astype(np.float32)


def compute_expert_v7_state(
    sim: Any,
    tracker: Any,
    base_obs: Optional[np.ndarray] = None,
    *,
    last_replan_tick: int = -999,
    recent_conflict_ticks: int = 0,
    decision_logs: Optional[list[dict[str, Any]]] = None,
) -> np.ndarray:
    """Add V7 graph and last-kit signals, yielding 30 features with the default macro base."""
    obs26 = compute_expert_v6_state(
        sim,
        tracker,
        base_obs,
        last_replan_tick=last_replan_tick,
        recent_conflict_ticks=recent_conflict_ticks,
        decision_logs=decision_logs,
    )
    net = getattr(sim, "network", None)
    nodes = getattr(net, "nodes", {}) if net is not None else {}
    if nodes and hasattr(net, "out_edges"):
        degs = [len(net.out_edges(nid)) for nid in nodes]
        corridor_bottleneck_frac = float(sum(1 for d in degs if d <= 2)) / float(len(degs))
        mean_node_degree_norm = float(np.clip((sum(degs) / float(len(degs))) / 6.0, 0.0, 1.0))
    else:
        corridor_bottleneck_frac = 0.0
        mean_node_degree_norm = 0.0

    ops = getattr(tracker, "operations", []) if tracker is not None else []
    unstarted = [op for op in ops if not getattr(op, "started", False)]
    task_map = {t.task_id: t for t in getattr(sim, "tasks", [])}
    cur_step = float(getattr(sim, "_step_cursor", 0))

    last_kit_tight = 0
    for op in unstarted:
        pending_kits = 0
        for tid in getattr(op, "kit_task_ids", ()):
            t = task_map.get(tid)
            if t is None:
                continue
            st = getattr(getattr(t, "status", ""), "value", str(getattr(t, "status", ""))).lower()
            if st not in ("completed", "failed"):
                pending_kits += 1
        if pending_kits == 1:
            due = float(getattr(op, "due_step", 10**6))
            proc = float(getattr(op, "process_steps", 0))
            if (due - cur_step - proc) < 25.0:
                last_kit_tight += 1
    last_kit_tight_ratio = float(last_kit_tight) / float(len(unstarted)) if unstarted else 0.0

    agv_loads: dict[str, int] = {}
    for t in getattr(sim, "tasks", []):
        st = getattr(getattr(t, "status", ""), "value", str(getattr(t, "status", ""))).lower()
        aid = getattr(t, "assigned_agv", None)
        if aid and st in ("assigned", "picked"):
            agv_loads[aid] = agv_loads.get(aid, 0) + 1
    max_agv_q = max(agv_loads.values(), default=0)
    active_queue_depth_norm = float(np.clip(float(max_agv_q) / 6.0, 0.0, 1.0))

    extra4 = np.array(
        [
            corridor_bottleneck_frac,
            mean_node_degree_norm,
            last_kit_tight_ratio,
            active_queue_depth_norm,
        ],
        dtype=np.float32,
    )
    return np.concatenate([obs26, extra4]).astype(np.float32)


def compute_rcdr_drift_signals(
    sim: Any,
    tracker: Any,
    decision_logs: Optional[list[dict[str, Any]]] = None,
) -> tuple[float, float, float, float, float, float]:
    """Compute strictly causal IJAETR-26 RCDR rolling conformal drift & LTM status features."""
    tick = int(getattr(sim, "_step_cursor", 0))
    faulted_set = set(getattr(sim, "_faulted_agvs", set()))

    def _tstat(t: Any) -> str:
        s = getattr(t, "status", "")
        return getattr(s, "value", str(s)).lower()

    def _astat(a: Any) -> str:
        s = getattr(a, "state", "")
        return getattr(s, "value", str(s)).lower()

    agv_rem = {a.agv_id: max(0.0, float(getattr(a, "remaining_job_steps", 0))) for a in sim.agvs}
    est_active_cmax = float(tick)
    for t in getattr(sim, "tasks", []):
        if t.release_step > tick or getattr(t, "hidden_until_release", False):
            continue
        st = _tstat(t)
        if st in ("completed", "failed"):
            continue
        rem = agv_rem.get(t.assigned_agv or "", 14.0) if t.assigned_agv else 18.0
        if t.assigned_agv in faulted_set and st == "assigned":
            rem = max(rem, 32.0)
        est_active_cmax = max(est_active_cmax, float(tick) + max(2.0, rem))

    ops = getattr(tracker, "operations", []) if tracker is not None else []
    uncompleted_ops = [
        op for op in ops
        if not (getattr(op, "started", False) and getattr(op, "end_step", None) is not None and tick >= int(op.end_step))
    ]
    late_ops = 0
    for op in uncompleted_ops:
        if getattr(op, "started", False) and getattr(op, "end_step", None) is not None:
            est_en = float(op.end_step)
        else:
            est_en = max(float(tick), est_active_cmax - 4.0) + float(getattr(op, "proc_steps", 15))
        if est_en > float(getattr(op, "due_step", 10**6)):
            late_ops += 1
        est_active_cmax = max(est_active_cmax, est_en)
    rcdr_late_op_ratio = float(late_ops) / float(len(uncompleted_ops)) if uncompleted_ops else 0.0

    logs = decision_logs or []
    ewma_miscov = 0.0
    pred_drift = 0.0
    if logs:
        last_pred_mk = 0
        for row in reversed(logs):
            pmk = int(row.get("predicted_makespan", 0))
            if pmk > 0:
                last_pred_mk = pmk
                break
        if last_pred_mk > 0:
            pred_drift = float(np.clip(max(0.0, est_active_cmax - float(last_pred_mk)) / 80.0, 0.0, 1.0))

        # Rolling EWMA conformal interval miscoverage from prior accepted prediction checkpoints
        valid_hist = [row for row in logs if row.get("predicted_makespan", 0) > 0]
        if valid_hist:
            alpha_ewma = 0.35
            for idx_r, row in enumerate(valid_hist[-8:]):
                p_mk = float(row.get("predicted_makespan", 0))
                if idx_r + 1 < len(valid_hist[-8:]):
                    nxt = valid_hist[-8:][idx_r + 1]
                    nxt_mk = float(nxt.get("predicted_makespan", p_mk))
                    slip = max(0.0, nxt_mk - p_mk) > 10.0
                else:
                    slip = (est_active_cmax - p_mk) > 12.0
                ewma_miscov = (1.0 - alpha_ewma) * ewma_miscov + alpha_ewma * (1.0 if slip else 0.0)

    tw_map = getattr(sim, "_traffic_weights_q3", {}) or {}
    ltm_pressure = float(np.clip(float(sum(tw_map.values())) / 120.0, 0.0, 1.0))
    blocked_since = getattr(sim, "_blocked_since", {})
    n_wait = sum(
        1
        for a in sim.agvs
        if a.agv_id not in faulted_set and (a.agv_id in blocked_since or _astat(a) in ("blocked", "parking"))
    )
    sim_wait_rate = float(np.clip(float(n_wait) / max(1.0, float(len(sim.agvs))), 0.0, 1.0))
    replan_spent = float(np.clip(float(len(logs)) / 24.0, 0.0, 1.0))
    return (
        pred_drift,
        float(np.clip(ewma_miscov, 0.0, 1.0)),
        rcdr_late_op_ratio,
        ltm_pressure,
        sim_wait_rate,
        replan_spent,
    )


def compute_expert_v8_state(
    sim: Any,
    tracker: Any,
    base_obs: Optional[np.ndarray] = None,
    *,
    last_replan_tick: int = -999,
    recent_conflict_ticks: int = 0,
    decision_logs: Optional[list[dict[str, Any]]] = None,
) -> np.ndarray:
    """Compute strictly causal 36-D V8 state combining 30-D V7 signals + 6 RCDR/LTM drift signals."""
    obs30 = compute_expert_v7_state(
        sim,
        tracker,
        base_obs,
        last_replan_tick=last_replan_tick,
        recent_conflict_ticks=recent_conflict_ticks,
        decision_logs=decision_logs,
    )
    extra6 = np.array(
        compute_rcdr_drift_signals(sim, tracker, decision_logs=decision_logs),
        dtype=np.float32,
    )
    return np.concatenate([obs30, extra6]).astype(np.float32)


def compute_v9_window_and_coupling_signals(
    sim: Any,
    tracker: Any,
) -> tuple[float, float]:
    """Compute strictly causal open compute-window tightness and joint resource coupling pressure."""
    tick = int(getattr(sim, "_step_cursor", 0))
    faulted_set = set(getattr(sim, "_faulted_agvs", set()))

    def _tstat(t: Any) -> str:
        s = getattr(t, "status", "")
        return getattr(s, "value", str(s)).lower()

    open_ws: list[int] = []
    for t in getattr(sim, "tasks", []):
        if int(getattr(t, "release_step", 0)) > tick:
            continue
        st_t = _tstat(t)
        if (
            st_t == "assigned"
            and t.assigned_agv in faulted_set
            and tick >= int(getattr(t, "secondary_window_open_step", 0))
        ):
            w_val = int(getattr(t, "adjustable_window_steps", 6))
            if w_val > 0:
                open_ws.append(w_val)
        elif st_t in ("pending", "unassigned", "assigned") and getattr(t, "kitting_bottleneck_active", False):
            w_val = int(getattr(t, "adjustable_window_steps", 3))
            if w_val > 0:
                open_ws.append(w_val)
    min_window_norm = min(1.0, float(min(open_ws)) / 6.0) if open_ws else 1.0

    ops_unstarted = [
        op
        for op in (getattr(tracker, "operations", []) if tracker is not None else [])
        if not getattr(op, "started", False)
    ]
    if not ops_unstarted:
        return float(min_window_norm), 0.0

    bay_cnt: dict[str, int] = {}
    crew_cnt: dict[int, int] = {}
    tool_cnt: dict[int, int] = {}
    for op in ops_unstarted:
        for b in (getattr(op, "eligible_bays", ()) or (op.bay_id,)):
            bay_cnt[str(b)] = bay_cnt.get(str(b), 0) + 1
        for c in (getattr(op, "eligible_crews", ()) or (op.crew_id,)):
            crew_cnt[int(c)] = crew_cnt.get(int(c), 0) + 1
        tool_id = int(getattr(op, "tool_id", -1))
        tool_cnt[tool_id] = tool_cnt.get(tool_id, 0) + 1

    coupled = 0
    for op in ops_unstarted:
        bays = getattr(op, "eligible_bays", ()) or (op.bay_id,)
        crews = getattr(op, "eligible_crews", ()) or (op.crew_id,)
        tool_id = int(getattr(op, "tool_id", -1))
        if (
            max((bay_cnt.get(str(b), 0) for b in bays), default=0) >= 2
            or max((crew_cnt.get(int(c), 0) for c in crews), default=0) >= 2
            or tool_cnt.get(tool_id, 0) >= 2
        ):
            coupled += 1
    coupling_pressure = min(1.0, float(coupled) / float(len(ops_unstarted)))
    return float(min_window_norm), float(coupling_pressure)


def compute_expert_v9_state(
    sim: Any,
    tracker: Any,
    base_obs: Optional[np.ndarray] = None,
    *,
    last_replan_tick: int = -999,
    recent_conflict_ticks: int = 0,
    decision_logs: Optional[list[dict[str, Any]]] = None,
) -> np.ndarray:
    """Compute strictly causal 38-D V9 state combining 36-D V8 state + window tightness & CP-SAT coupling."""
    obs36 = compute_expert_v8_state(
        sim,
        tracker,
        base_obs,
        last_replan_tick=last_replan_tick,
        recent_conflict_ticks=recent_conflict_ticks,
        decision_logs=decision_logs,
    )
    extra2 = np.array(
        compute_v9_window_and_coupling_signals(sim, tracker),
        dtype=np.float32,
    )
    return np.concatenate([obs36, extra2]).astype(np.float32)


def should_query_expert_controller(
    obs_exp: np.ndarray,
    exp_mask: np.ndarray,
    tick: int,
    last_decision_tick: int,
    epoch_interval: int = 12,
    prev_emerg: Any = False,
    in_secondary_hold: bool = False,
) -> tuple[bool, tuple[bool, bool]]:
    """Opportunity-gated SMDP trigger matching strict causality across the 9-action Expert Portfolio."""
    cur_f = bool(float(obs_exp[18]) > 0.5)
    cur_u = bool(float(obs_exp[19]) > 0.5)
    if isinstance(prev_emerg, tuple) and len(prev_emerg) == 2:
        prev_f, prev_u = bool(prev_emerg[0]), bool(prev_emerg[1])
    else:
        prev_f = prev_u = bool(prev_emerg)
    cur_state = (cur_f, cur_u)

    if in_secondary_hold:
        return False, cur_state
    if not any(exp_mask[idx] == 1 for idx in range(1, min(len(exp_mask), len(EXPERT_V7_SPECS)))):
        return False, cur_state
    rising_f = cur_f and not prev_f
    rising_u = cur_u and not prev_u
    if (rising_f or rising_u) and float(obs_exp[16]) < 0.5:
        return True, cur_state
    if cur_f or cur_u:
        return (tick - last_decision_tick) >= min(epoch_interval, 12), cur_state
    if float(obs_exp[11]) >= 0.92 or float(obs_exp[2]) >= 0.92:
        return False, cur_state
    cooldown_ready = float(obs_exp[7]) >= 0.08 and (tick - last_decision_tick) >= 12
    has_leverage = (
        float(obs_exp[8]) >= 0.08
        or float(obs_exp[13]) >= 0.12
        or float(obs_exp[9]) >= 0.04
        or float(obs_exp[4]) < 0.30
        or float(obs_exp[17]) >= 0.25
        or float(obs_exp[10]) >= 0.08
        or (float(obs_exp[12]) >= 0.85 and float(obs_exp[7]) >= 0.10)
    )
    return bool(cooldown_ready and has_leverage), cur_state


def should_query_v10_controller(
    obs_v9: np.ndarray,
    exp_mask: np.ndarray,
    tick: int,
    last_decision_tick: int,
    epoch_interval: int = 16,
    prev_emerg: Any = False,
    in_secondary_hold: bool = False,
) -> tuple[bool, tuple[bool, bool]]:
    """Churn-calibrated V10 RCDR trigger suppressing low-leverage late/congested churn."""
    cur_f = bool(float(obs_v9[18]) > 0.5)
    cur_u = bool(float(obs_v9[19]) > 0.5)
    if isinstance(prev_emerg, tuple) and len(prev_emerg) == 2:
        prev_f, prev_u = bool(prev_emerg[0]), bool(prev_emerg[1])
    else:
        prev_f = prev_u = bool(prev_emerg)
    cur_state = (cur_f, cur_u)

    if in_secondary_hold:
        return False, cur_state
    if not any(exp_mask[idx] == 1 for idx in range(1, min(len(exp_mask), len(EXPERT_V10_SPECS)))):
        return False, cur_state

    # 1. Episode kickoff optimization once first tasks release
    if last_decision_tick < 0 and tick <= 8:
        return True, cur_state

    # 2. Immediate emergency trigger on rising fault or urgent kitting disturbance
    rising_f = cur_f and not prev_f
    rising_u = cur_u and not prev_u
    if (rising_f or rising_u) and float(obs_v9[16]) < 0.5:
        return True, cur_state
    if cur_f or cur_u:
        return (tick - last_decision_tick) >= min(epoch_interval, 10), cur_state

    late_ops = float(obs_v9[32]) if len(obs_v9) > 32 else 0.0
    progress_t = float(obs_v9[11]) if len(obs_v9) > 11 else 0.0
    if progress_t >= 0.80 and late_ops < 0.35:
        return False, cur_state
    if float(obs_v9[2]) >= 0.85:
        return False, cur_state

    # 3. Tighter RCDR drift threshold (avoid over-triggering on benign grid waiting noise)
    pred_drift = float(obs_v9[30]) if len(obs_v9) > 30 else 0.0
    ewma_miscov = float(obs_v9[31]) if len(obs_v9) > 31 else 0.0
    rcdr_alert = (
        ((pred_drift >= 0.42 and ewma_miscov >= 0.65) or pred_drift >= 0.65)
        and (tick - last_decision_tick) >= 14
        and progress_t < 0.80
    )
    if rcdr_alert:
        return True, cur_state

    # 4. Calibrated calm leverage check with extended cooldown
    cooldown_ready = (tick - last_decision_tick) >= epoch_interval
    has_leverage = (
        float(obs_v9[8]) >= 0.16
        or float(obs_v9[13]) >= 0.18
        or float(obs_v9[9]) >= 0.10
        or float(obs_v9[4]) < 0.25
        or float(obs_v9[17]) >= 0.30
        or late_ops >= 0.28
    )
    return bool(cooldown_ready and has_leverage), cur_state
