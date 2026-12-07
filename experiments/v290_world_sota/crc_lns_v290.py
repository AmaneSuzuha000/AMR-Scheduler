"""v2.9.0 Exact-Certified CRC-LNS: Sousa-Wolsey TI-LP + Deadhead LB, ALNS 4-Destroy, Dual-Neighborhood VNS."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict
from math import ceil
from random import Random
from statistics import mean
from time import perf_counter

import numpy as np
from ortools.sat.python import cp_model as cp
from scipy.optimize import linprog
from scipy.sparse import csr_matrix, lil_matrix

from experiments.v260_integrated_prod_logistics.exact_joint_cpsat import (
    Slot, _color_bays, make_instance, verify_joint_schedule,
)
from experiments.v270_commitment_dynamic_opt.crc_lns_solver import (
    Shop, SequenceInsertion as FullReplay, cone, local_freeze, percentile99, sequences, warm_start,
)
from experiments.v280_high_concurrency_traffic.crc_lns_v280 import (
    SequenceInsertion as SequenceInsertionV280,
    bounds as bounds_v280,
    cpsat as cpsat_cone,
    objective,
    search as search_v280,
    verify,
)

WIDTHS_V290 = (3, 4, 5, 6, 8, 10, 12, 15)
CASES_V290 = [(10051 + i * 5 + j, width) for i, width in enumerate(WIDTHS_V290) for j in range(5)]
ARM_V280 = 'CRC_LNS_v280_Full'
ARM_V290 = 'CRC_LNS_v290_SOTA'
ARMS_V290 = (ARM_V280, ARM_V290)


def deadhead_lower_bound(shop: Shop) -> int:
    """Provably valid lower bound on total empty travel across all AGV tasks.

    Every AGV task t is either the first task on one of the V vehicles (cost >= h_min(t))
    or immediately preceded by another task p != t sharing an eligible vehicle (cost >= p_min(t)).
    At most V tasks can pay h_min instead of p_min, so adding the V most negative (h_min - p_min)
    terms to sum(p_min) is a strict lower bound for any number of active vehicles in [0, V].
    """
    n_vehicles = len(shop.instance.vehicles)
    homes = {v.id: v.home for v in shop.instance.vehicles}
    agv_keys = list(shop.eligible.keys())
    p_mins: list[int] = []
    diffs: list[int] = []
    for t in agv_keys:
        elig = shop.eligible[t]
        h_min = min(shop.empty[t, v, homes[v]] for v in elig)
        p_cands = [
            shop.empty[t, v, shop.jobs[p].dropoff]
            for v in elig for p in agv_keys if p != t and v in shop.eligible[p]
        ]
        p_min = min(p_cands) if p_cands else h_min
        p_mins.append(p_min)
        diffs.append(h_min - p_min)
    diffs.sort()
    return sum(p_mins) + sum(min(0, d) for d in diffs[:n_vehicles])


def _earliest_and_wagon_tails(shop: Shop) -> tuple[dict[str, int], dict[str, int], set[str]]:
    inst = shop.instance
    # Explicit topological order (independent of inst.tasks listing order)
    unmet = {t.id: len(t.predecessors) for t in inst.tasks}
    ready = [t.id for t in inst.tasks if unmet[t.id] == 0]
    topo: list[str] = []
    for k in ready:
        topo.append(k)
        for c in shop.children[k]:
            unmet[c] -= 1
            if unmet[c] == 0:
                ready.append(c)
    earliest: dict[str, int] = {}
    for k in topo:
        t = shop.jobs[k]
        earliest[k] = max(
            inst.wagons[t.wagon].release,
            max((earliest[p] + shop.duration[p] for p in t.predecessors), default=0),
        )
    # Exact backward tail to each wagon's completion sink (only ancestors of w.completion affect C_max/tardiness)
    ancestors: set[str] = {w.completion for w in inst.wagons}
    wagon_tail: dict[str, int] = {k: 0 for k in topo}
    for k in reversed(topo):
        if k not in ancestors:
            continue
        t = shop.jobs[k]
        for p in t.predecessors:
            if shop.jobs[p].wagon == t.wagon:
                ancestors.add(p)
                wagon_tail[p] = max(wagon_tail[p], shop.duration[k] + wagon_tail[k])
    return earliest, wagon_tail, ancestors


def _dual_certified_lp_lb(c_arr: np.ndarray, A_ub: csr_matrix | None, b_ub: np.ndarray | None,
                          A_eq: csr_matrix | None, b_eq: np.ndarray | None, lb_arr: np.ndarray,
                          ub_arr: np.ndarray, res) -> tuple[int, bool]:
    """Compute a weak-duality-certified integer lower bound directly from LP dual multipliers.

    For min c^T x s.t. A_eq x = b_eq, A_ub x <= b_ub, l <= x <= u:
    any (y_eq, y_ub) with y_ub <= 0 and rc = c - A_eq^T y_eq - A_ub^T y_ub satisfies
      - rc_k >= 0 strictly whenever u_k = +inf, and rc_k <= 0 strictly whenever l_k = -inf;
      - dual_val = y_eq^T b_eq + y_ub^T b_ub + sum_{u_k<inf} min(0, rc_k)*u_k + sum_{l_k>-inf} max(0, rc_k)*l_k <= Z*.
    Never clips negative reduced costs on unbounded variables; rejects infeasible duals with (0, False).
    """
    if not res.success or res.status != 0:
        return 0, False
    c_arr = np.asarray(c_arr, dtype=np.float64)
    lb_arr = np.asarray(lb_arr, dtype=np.float64)
    ub_arr = np.asarray(ub_arr, dtype=np.float64)
    n_vars = c_arr.shape[0]
    if A_ub is None or b_ub is None or len(b_ub) == 0:
        A_ub = csr_matrix((0, n_vars), dtype=np.float64)
        b_ub = np.zeros(0, dtype=np.float64)
        y_ub = np.zeros(0, dtype=np.float64)
    else:
        if res.ineqlin is None or res.ineqlin.marginals is None:
            return 0, False
        A_ub = csr_matrix(A_ub, dtype=np.float64)
        b_ub = np.asarray(b_ub, dtype=np.float64)
        # Strictly enforce y_ub <= 0 so A_ub x <= b_ub relaxation is unconditionally dual-feasible
        y_ub = np.minimum(0.0, np.asarray(res.ineqlin.marginals, dtype=np.float64))
    if A_eq is None or b_eq is None or len(b_eq) == 0:
        A_eq = csr_matrix((0, n_vars), dtype=np.float64)
        b_eq = np.zeros(0, dtype=np.float64)
        y_eq = np.zeros(0, dtype=np.float64)
    else:
        if res.eqlin is None or res.eqlin.marginals is None:
            return 0, False
        A_eq = csr_matrix(A_eq, dtype=np.float64)
        b_eq = np.asarray(b_eq, dtype=np.float64)
        y_eq = np.asarray(res.eqlin.marginals, dtype=np.float64).copy()
    if not (np.all(np.isfinite(y_eq)) and np.all(np.isfinite(y_ub))):
        return 0, False

    def _eval_rc(yeq: np.ndarray, yub: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        rc_v = c_arr - A_eq.T.dot(yeq) - A_ub.T.dot(yub)
        err_v = 1e-13 * (
            np.abs(c_arr)
            + np.abs(A_eq).T.dot(np.abs(yeq))
            + np.abs(A_ub).T.dot(np.abs(yub))
        )
        return rc_v, err_v

    rc, rc_err = _eval_rc(y_eq, y_ub)
    unbounded_u = np.isinf(ub_arr)
    unbounded_l = np.isinf(lb_arr)

    # Repair ONLY sub-1e-11 IEEE-754 drift on strictly positive-cost unbounded columns via
    # dual-feasible downward scaling of y_ub (keeping y_ub <= 0), then re-check strictly.
    bad_u = np.flatnonzero(unbounded_u & ((rc - rc_err) < 0.0))
    if bad_u.size > 0:
        A_ub_csc = A_ub.tocsc()
        A_eq_csc = A_eq.tocsc()
        for j in bad_u:
            if c_arr[j] <= 0.0 or rc[j] < -1e-11 or A_eq_csc.indptr[j] != A_eq_csc.indptr[j + 1]:
                return 0, False
            cs, ce = A_ub_csc.indptr[j], A_ub_csc.indptr[j + 1]
            rows_j = A_ub_csc.indices[cs:ce]
            vals_j = A_ub_csc.data[cs:ce]
            mask = (vals_j < 0.0) & (y_ub[rows_j] < 0.0)
            neg_rows = rows_j[mask]
            if neg_rows.size == 0:
                return 0, False
            neg_contrib = float(np.dot(vals_j[mask], y_ub[neg_rows]))
            avail = float(rc[j] + neg_contrib) - 4.0 * float(rc_err[j])
            if avail <= 0.0 or neg_contrib <= 0.0:
                return 0, False
            y_ub[neg_rows] *= min(1.0, avail / neg_contrib)
        rc, rc_err = _eval_rc(y_eq, y_ub)

    # Strict unconditional dual-feasibility certificate check (zero negative clipping on unbounded vars)
    if np.any((rc - rc_err)[unbounded_u] < 0.0) or np.any((rc + rc_err)[unbounded_l] > 0.0):
        return 0, False

    rc_lo = rc - rc_err
    rc_hi = rc + rc_err
    finite_u = np.where(unbounded_u, 0.0, ub_arr)
    finite_l = np.where(unbounded_l, 0.0, lb_arr)
    u_term = np.where(finite_u >= 0.0, np.minimum(0.0, rc_lo) * finite_u, np.minimum(0.0, rc_hi) * finite_u)
    l_term = np.where(finite_l >= 0.0, np.maximum(0.0, rc_lo) * finite_l, np.maximum(0.0, rc_hi) * finite_l)
    dot_err = 1e-12 * (
        float(np.dot(np.abs(y_eq), np.abs(b_eq)))
        + float(np.dot(np.abs(y_ub), np.abs(b_ub)))
        + float(np.sum(np.abs(u_term)))
        + float(np.sum(np.abs(l_term)))
    )
    dual_val = (
        float(np.dot(y_eq, b_eq))
        + float(np.dot(y_ub, b_ub))
        + float(np.sum(u_term))
        + float(np.sum(l_term))
        - dot_err
    )
    if not np.isfinite(dual_val):
        return 0, False
    if dual_val <= 0.0:
        return 0, True
    safe_lb = min(dual_val, float(res.fun)) - 1e-6 * max(1.0, abs(dual_val))
    return max(0, int(ceil(safe_lb))), True


def _time_indexed_pool_lp_lb_certified(shop: Shop, pool_tasks: list, cap: int, earliest: dict[str, int],
                                       wagon_tail: dict[str, int], horizon: int,
                                       ancestors: set[str] | None = None) -> tuple[int, bool]:
    """Solve the infinite-horizon Sousa-Wolsey TI-LP and return (integer_lb, dual_certified)."""
    if not pool_tasks:
        return 0, True
    inst = shop.instance
    if ancestors is None:
        _, _, ancestors = _earliest_and_wagon_tails(shop)
    a, b, _ = inst.weights
    # Only include direct convex wagon-tardiness on x_{j,tau}/y_j when each wagon appears <= 1 time
    # among completion-ancestor tasks in pool_tasks.
    wagon_counts: dict[int, int] = defaultdict(int)
    for t in pool_tasks:
        if t.id in ancestors:
            wagon_counts[t.wagon] += 1
    single_per_wagon = all(cnt == 1 for cnt in wagon_counts.values())

    var_idx: dict[tuple[int, int], int] = {}
    overflow_idx: dict[int, int] = {}
    c_vec = [float(a)]  # col 0 = C_max
    for j_i, t in enumerate(pool_tasks):
        w = inst.wagons[t.wagon]
        p = shop.duration[t.id]
        r = earliest[t.id]
        q = wagon_tail[t.id]
        is_anc = t.id in ancestors
        max_tau = horizon - p
        if max_tau >= r:
            for tau in range(r, max_tau + 1):
                var_idx[(j_i, tau)] = len(c_vec)
                if single_per_wagon and is_anc:
                    tard = max(0, tau + p + q - w.due)
                    c_vec.append(float(b * w.weight * tard))
                else:
                    c_vec.append(0.0)
        # Unconditional overflow variable y_j for tau >= max(r, H - p + 1)
        overflow_idx[j_i] = len(c_vec)
        ov_finish = max(r + p, horizon + 1) + q
        if single_per_wagon and is_anc:
            c_vec.append(float(b * w.weight * max(0, ov_finish - w.due)))
        else:
            c_vec.append(0.0)

    n_vars = len(c_vec)
    n_jobs = len(pool_tasks)
    extra_cols = 0
    tard_col: dict[int, int] = {}
    if not single_per_wagon:
        for w_idx, w in enumerate(inst.wagons):
            tard_col[w_idx] = n_vars + extra_cols
            c_vec.append(float(b * w.weight))
            extra_cols += 1
        n_vars += extra_cols

    A_eq = lil_matrix((n_jobs, n_vars))
    b_eq = np.ones(n_jobs)
    for (j_i, _), col in var_idx.items():
        A_eq[j_i, col] = 1.0
    for j_i, col in overflow_idx.items():
        A_eq[j_i, col] = 1.0

    rows_ub: list[list[tuple[int, float]]] = []
    rhs_ub: list[float] = []
    # 1. Capacity rows over [0, horizon) (overflow y_j contributes 0 capacity -> valid relaxation)
    occ_by_u: list[list[tuple[int, float]]] = [[] for _ in range(horizon)]
    for j_i, t in enumerate(pool_tasks):
        p = shop.duration[t.id]
        r = earliest[t.id]
        for tau in range(r, horizon - p + 1):
            col = var_idx[(j_i, tau)]
            for u in range(tau, min(horizon, tau + p)):
                occ_by_u[u].append((col, 1.0))
    for terms in occ_by_u:
        if len(terms) > cap:
            rows_ub.append(terms)
            rhs_ub.append(float(cap))
    # 2. Makespan rows (& tardiness rows for multi-task-per-wagon pools), strictly for completion ancestors
    for j_i, t in enumerate(pool_tasks):
        if t.id not in ancestors:
            continue
        p = shop.duration[t.id]
        r = earliest[t.id]
        q = wagon_tail[t.id]
        ov_finish = max(r + p, horizon + 1) + q
        mk_terms = [(0, -1.0), (overflow_idx[j_i], float(ov_finish))]
        for tau in range(r, horizon - p + 1):
            mk_terms.append((var_idx[(j_i, tau)], float(tau + p + q)))
        rows_ub.append(mk_terms)
        rhs_ub.append(0.0)
        if not single_per_wagon:
            w = inst.wagons[t.wagon]
            t_terms = [(tard_col[t.wagon], -1.0), (overflow_idx[j_i], float(ov_finish))]
            for tau in range(r, horizon - p + 1):
                t_terms.append((var_idx[(j_i, tau)], float(tau + p + q)))
            rows_ub.append(t_terms)
            rhs_ub.append(float(w.due))

    indptr = [0]
    indices: list[int] = []
    data: list[float] = []
    for r_terms in rows_ub:
        for col, val in r_terms:
            indices.append(col)
            data.append(val)
        indptr.append(len(indices))
    A_ub = csr_matrix((data, indices, indptr), shape=(len(rows_ub), n_vars))
    A_eq_csr = A_eq.tocsr()
    b_ub_arr = np.array(rhs_ub, dtype=np.float64)
    c_arr = np.array(c_vec, dtype=np.float64)
    global_cmax_lb = max(earliest[w.completion] + shop.duration[w.completion] for w in inst.wagons)
    bounds = [(float(global_cmax_lb), None)] + [(0.0, 1.0)] * (n_vars - 1 - extra_cols) + [(0.0, None)] * extra_cols
    lb_arr = np.array([lo for lo, _ in bounds], dtype=np.float64)
    ub_arr = np.array([np.inf if hi is None else hi for _, hi in bounds], dtype=np.float64)
    res = linprog(c_arr, A_ub=A_ub, b_ub=b_ub_arr, A_eq=A_eq_csr, b_eq=b_eq, bounds=bounds, method='highs')
    return _dual_certified_lp_lb(c_arr, A_ub, b_ub_arr, A_eq_csr, b_eq, lb_arr, ub_arr, res)


def time_indexed_pool_lp_lb(shop: Shop, pool_tasks: list, cap: int, earliest: dict[str, int],
                            wagon_tail: dict[str, int], horizon: int,
                            ancestors: set[str] | None = None) -> int:
    """Unconditionally valid Sousa-Wolsey (1992) Time-Indexed LP lower bound on a*C_max + b*sum(w_i*T_i)."""
    return _time_indexed_pool_lp_lb_certified(shop, pool_tasks, cap, earliest, wagon_tail, horizon, ancestors)[0]


def bounds_v290(shop: Shop) -> dict[str, int | str | bool]:
    """Provably valid dual-certified lower bound combining v2.8.0 cuts, Sousa-Wolsey TI-LP, and deadhead LB."""
    dh_lb = deadhead_lower_bound(shop)
    c_weight = shop.instance.weights[2]
    earliest, wagon_tail, ancestors = _earliest_and_wagon_tails(shop)
    all_ancestors = len(ancestors) == len(shop.instance.tasks)
    b280 = bounds_v280(shop) if all_ancestors else dict(
        critical_chain=0, cumulative_workload=0, unary_disjunctive=0, tight=0,
    )
    ub_sched = shop.build('coupled')
    horizon = max(s.end for s in ub_sched.values()) + 60

    best_ti_lp = 0
    best_pool = 'none'
    best_pool_certified = True
    all_pools_certified = True
    for pname, cap in shop.instance.bays.items():
        ptasks = [t for t in shop.instance.tasks if t.resource == pname]
        if not ptasks or cap <= 0:
            continue
        val, cert = _time_indexed_pool_lp_lb_certified(shop, ptasks, cap, earliest, wagon_tail, horizon, ancestors=ancestors)
        all_pools_certified = all_pools_certified and cert
        if val > best_ti_lp:
            best_ti_lp, best_pool, best_pool_certified = val, pname, cert
    # Also evaluate exact AGV pools
    for opt in sorted(set(shop.eligible.values())):
        opt_s = set(opt)
        ptasks = [t for t in shop.instance.tasks if t.resource == 'AGV' and set(shop.eligible[t.id]) <= opt_s]
        if not ptasks or len(opt) <= 0:
            continue
        val, cert = _time_indexed_pool_lp_lb_certified(shop, ptasks, len(opt), earliest, wagon_tail, horizon, ancestors=ancestors)
        all_pools_certified = all_pools_certified and cert
        if val > best_ti_lp:
            best_ti_lp, best_pool, best_pool_certified = val, f'AGV:{",".join(opt)}', cert

    # Both b280['tight'] (when all_ancestors holds) and best_ti_lp lower-bound (a*C_max + b*tardiness)
    # omitting c*deadhead, while c_weight * dh_lb lower-bounds c*deadhead independently.
    tight_v290 = max(b280['tight'], best_ti_lp) + c_weight * dh_lb
    return dict(
        critical_chain=b280['critical_chain'],
        cumulative_workload=b280['cumulative_workload'],
        unary_disjunctive=b280['unary_disjunctive'],
        tight_v280=b280['tight'],
        time_indexed_lp=best_ti_lp,
        time_indexed_pool=best_pool,
        deadhead_lb=dh_lb,
        all_tasks_completion_ancestors=all_ancestors,
        dual_certified=bool(all_pools_certified and best_pool_certified),
        tight=tight_v290,
    )


def _wagon_tardiness_order(shop: Shop, schedule: dict[str, Slot]) -> list[tuple[int, int]]:
    """Return [(weighted_tardiness, wagon_idx), ...] sorted descending."""
    ranked = []
    for i, w in enumerate(shop.instance.wagons):
        end = schedule[w.completion].end
        wt = w.weight * max(0, end - w.due)
        ranked.append((wt, i))
    return sorted(ranked, reverse=True)


def _multi_start_seed(shop: Shop, evaluator: SequenceInsertionV280) -> tuple[dict[str, Slot], int]:
    """Evaluate fast constructive initializers (including v2.7/v2.8 warm_start) and pick the best verified schedule."""
    ws_best, _, *_ = warm_start(shop)
    best = evaluator.evaluate(sequences(ws_best), {}, True) or ws_best
    best_val = objective(shop, best)
    coupled = evaluator.evaluate(sequences(shop.build('coupled')), {}, True)
    if coupled is not None and (c_val := objective(shop, coupled)) < best_val:
        best, best_val = coupled, c_val
    # Alternative priority seeds: sort bay & AGV tasks by wagon due date / WSPT urgency
    inst = shop.instance
    due_key = {t.id: (inst.wagons[t.wagon].due, -inst.wagons[t.wagon].weight, t.wagon, t.id) for t in inst.tasks}
    wspt_key = {t.id: (inst.wagons[t.wagon].due / max(1, inst.wagons[t.wagon].weight), t.wagon, t.id) for t in inst.tasks}
    base_order = sequences(best)
    for key_fn in (due_key, wspt_key):
        trial = {}
        for unit, seq in base_order.items():
            # Preserve intra-wagon order while reordering cross-wagon contention by priority key
            by_wagon: dict[int, list[str]] = defaultdict(list)
            for k in seq:
                by_wagon[shop.jobs[k].wagon].append(k)
            # Greedy merge by priority key
            merged: list[str] = []
            heads = {w: 0 for w in by_wagon}
            total = len(seq)
            while len(merged) < total:
                w_best = min(
                    (w for w, idx in heads.items() if idx < len(by_wagon[w])),
                    key=lambda w: key_fn[by_wagon[w][heads[w]]],
                )
                merged.append(by_wagon[w_best][heads[w_best]])
                heads[w_best] += 1
            trial[unit] = merged
        cand = evaluator.evaluate(trial, {}, True)
        if cand is not None:
            val = objective(shop, cand)
            if val < best_val:
                best, best_val = cand, val
    return best, best_val


def _destroy_cone(shop: Shop, incumbent: dict[str, Slot], op_name: str, radius: int, step: int, rng: Random) -> set[str]:
    """4-operator ALNS destroy portfolio targeting makespan, weighted tardiness, bays, and AGV chains."""
    if op_name == 'D1_CriticalCone':
        return cone(shop, incumbent, radius, step)
    if op_name == 'D2_TardyWagonCluster':
        ranked = _wagon_tardiness_order(shop, incumbent)
        tardy_w = [w for wt, w in ranked if wt > 0]
        if not tardy_w:
            tardy_w = [w for _, w in ranked]
        k = min(len(tardy_w), 2 + (radius >= 2))
        chosen = set(tardy_w[:k])
        # Also include 1 random neighbor wagon that overlaps in time with the top tardy wagon
        if len(chosen) < len(shop.instance.wagons):
            others = [i for i in range(len(shop.instance.wagons)) if i not in chosen]
            chosen.add(rng.choice(others))
        return {t.id for t in shop.instance.tasks if t.wagon in chosen}
    if op_name == 'D3_BottleneckWindow':
        # Pick highest-utilization single- or two-slot bay and release tasks overlapping a congested window
        bays = sorted(shop.instance.bays, key=lambda b: (shop.instance.bays[b], b))
        target_bay = bays[step % min(4, len(bays))]
        bay_slots = sorted((incumbent[t.id].start, incumbent[t.id].end, t.id)
                           for t in shop.instance.tasks if t.resource == target_bay)
        if not bay_slots:
            return cone(shop, incumbent, radius, step)
        pivot = bay_slots[rng.randrange(len(bay_slots))]
        lo, hi = pivot[0] - 20 - 8 * radius, pivot[1] + 20 + 8 * radius
        interior = {k for k, sl in incumbent.items() if sl.end >= lo and sl.start <= hi}
        # Cap interior size so CP-SAT repair stays fast and surgical
        if len(interior) > 48:
            ranked_t = sorted(interior, key=lambda k: abs(incumbent[k].start - pivot[0]))
            interior = set(ranked_t[:48])
        return interior
    # D4_AGVDeadheadChain: target the 2 vehicles with highest empty travel
    orders = sequences(incumbent)
    veh_dh = []
    for v in shop.instance.vehicles:
        src, dh = v.home, 0
        for k in orders.get(v.id, ()):
            dh += shop.empty[k, v.id, src]
            src = shop.jobs[k].dropoff
        veh_dh.append((dh, v.id))
    veh_dh.sort(reverse=True)
    top_v = {vid for _, vid in veh_dh[:2]}
    interior = {k for vid in top_v for k in orders.get(vid, ())}
    # Include immediate bay neighbors of those AGV legs
    for k in list(interior):
        for p in shop.jobs[k].predecessors:
            interior.add(p)
        for ch in shop.children[k]:
            interior.add(ch)
    if len(interior) > 52:
        ranked_t = sorted(interior, key=lambda k: (k not in shop.eligible, incumbent[k].start))
        interior = set(ranked_t[:52])
    return interior


def search_v290(shop: Shop, deadline: float) -> tuple[dict[str, Slot], dict]:
    """ALNS 4-operator destroy + Dual-Neighborhood VNS (AGV + Bay swaps) + CP-SAT cone repair."""
    rng = Random(f'v290/crc/{shop.instance.seed}')
    evaluator = SequenceInsertionV280(shop)
    incumbent, value = _multi_start_seed(shop, evaluator)
    operators = ('D1_CriticalCone', 'D2_TardyWagonCluster', 'D3_BottleneckWindow', 'D4_AGVDeadheadChain')
    op_weights = {op: 1.0 for op in operators}
    op_uses = defaultdict(int)
    op_wins = defaultdict(int)
    steps = repairs = improved_total = bay_swaps_accepted = agv_swaps_accepted = radius = 0

    while perf_counter() < deadline:
        # Adaptive roulette-wheel destroy selection
        total_w = sum(op_weights.values())
        pick = rng.random() * total_w
        acc = 0.0
        op = operators[0]
        for cand_op in operators:
            acc += op_weights[cand_op]
            if pick <= acc:
                op = cand_op
                break
        op_uses[op] += 1

        interior = _destroy_cone(shop, incumbent, op, radius, steps, rng)
        fixed = local_freeze(shop, incumbent, interior)
        order = sequences(incumbent)
        evaluator.evaluate(order, fixed, True)
        improved = False

        # --- Dual-Neighborhood Incremental VNS ---
        # N1: Bay-slot priority promotion for highest weighted-tardiness wagons!
        tardy_wagons = {w for wt, w in _wagon_tardiness_order(shop, incumbent)[:3] if wt > 0}
        if tardy_wagons:
            bay_units = [u for u in order if u not in evaluator.homes and len(order[u]) >= 2]
            rng.shuffle(bay_units)
            for bu in bay_units[:10]:
                if perf_counter() >= deadline:
                    break
                seq = order[bu]
                for idx in range(1, len(seq)):
                    if shop.jobs[seq[idx]].wagon in tardy_wagons and seq[idx] not in fixed and seq[idx - 1] not in fixed:
                        if shop.jobs[seq[idx]].wagon == shop.jobs[seq[idx - 1]].wagon:
                            continue
                        trial = order.copy()
                        swapped = seq.copy()
                        swapped[idx - 1], swapped[idx] = swapped[idx], swapped[idx - 1]
                        trial[bu] = swapped
                        cand = evaluator.evaluate(trial, fixed, True)
                        if cand is not None and (sc := objective(shop, cand)) < value:
                            incumbent, value, improved = cand, sc, True
                            order = sequences(incumbent)
                            improved_total += 1
                            bay_swaps_accepted += 1
                            break

        # N2: AGV task re-insertion & 2-swap within unlocked interior
        agv_moves = sorted((interior - fixed.keys()) & shop.eligible.keys())
        for m_i in range(36):
            if not agv_moves or perf_counter() >= deadline:
                break
            if m_i % 3 == 0 and len(agv_moves) >= 2:
                # 2-swap between two compatible AGV tasks
                k1, k2 = rng.sample(agv_moves, 2)
                u1, u2 = incumbent[k1].unit, incumbent[k2].unit
                if u2 in shop.eligible[k1] and u1 in shop.eligible[k2]:
                    trial = order.copy()
                    if u1 == u2:
                        s_list = order[u1].copy()
                        i1, i2 = s_list.index(k1), s_list.index(k2)
                        s_list[i1], s_list[i2] = s_list[i2], s_list[i1]
                        trial[u1] = s_list
                    else:
                        s1, s2 = order[u1].copy(), order[u2].copy()
                        s1[s1.index(k1)] = k2
                        s2[s2.index(k2)] = k1
                        trial[u1], trial[u2] = s1, s2
                    cand = evaluator.evaluate(trial, fixed, True)
                    if cand is not None and (sc := objective(shop, cand)) < value:
                        incumbent, value, improved = cand, sc, True
                        order = sequences(incumbent)
                        improved_total += 1
                        agv_swaps_accepted += 1
                        continue
            key = rng.choice(agv_moves)
            old, unit = incumbent[key].unit, rng.choice(shop.eligible[key])
            trial = order.copy()
            trial[old] = [k for k in order[old] if k != key]
            target = trial.get(unit, []).copy()
            at = min(range(len(target) + 1), key=lambda i: abs(incumbent[target[i]].start - incumbent[key].start)
                     if i < len(target) else 20)
            target.insert(max(0, min(len(target), at + rng.choice((-2, -1, 0, 1)))), key)
            trial[unit] = target
            cand = evaluator.evaluate(trial, fixed, True)
            if cand is not None and (sc := objective(shop, cand)) < value:
                incumbent, value, improved = cand, sc, True
                order = sequences(incumbent)
                improved_total += 1

        # Exact bounded CP-SAT repair on the destroyed cluster
        if deadline - perf_counter() > 0.05:
            slice_s = 0.85 if op == 'D2_TardyWagonCluster' else 0.65
            cand, _, _ = cpsat_cone(shop, incumbent, fixed, min(deadline, perf_counter() + slice_s), strict=True)
            repairs += 1
            if (sc := objective(shop, cand)) < value:
                incumbent, value, improved = cand, sc, True
                improved_total += 1

        if improved:
            op_wins[op] += 1
            op_weights[op] = min(6.0, 0.85 * op_weights[op] + 0.45)
        else:
            op_weights[op] = max(0.25, 0.92 * op_weights[op])
        steps += 1
        radius = 0 if improved else min(4, radius + 1)

    return incumbent, dict(
        steps=steps,
        cp_repairs=repairs,
        improvements=improved_total,
        bay_swaps_accepted=bay_swaps_accepted,
        agv_swaps_accepted=agv_swaps_accepted,
        operator_uses=dict(op_uses),
        operator_wins=dict(op_wins),
        eval_total_ms=sum(evaluator.latencies),
        eval_latency_ms_p99=percentile99(evaluator.latencies),
        eval_latency_ms_mean=mean(evaluator.latencies),
        seq_diff_calls=evaluator.calls,
        seq_diff_cache_hits=evaluator.hits,
        seq_diff_fallbacks=evaluator.fallbacks,
        dependency_slots_reused=evaluator.reused,
    )


def run_instance_v290(case: dict) -> dict:
    start = perf_counter()
    seed, width = case['seed'], case['W']
    budget = case.get('search_s', 15.0)
    ref_budget = case.get('reference_s', 60.0)
    t0 = perf_counter()
    ref_shop = Shop(make_instance(seed, width))
    ref_sched, cp_bound, status = cpsat_cone(ref_shop, ref_shop.build('coupled'), {}, t0 + ref_budget)
    ref_elapsed = perf_counter() - t0
    reference = dict(**verify(ref_shop, ref_sched), cp_lower_bound=cp_bound, elapsed_s=ref_elapsed, status=status)
    lb = bounds_v290(ref_shop)

    arms = {}
    # Run v2.8.0 baseline arm & v2.9.0 SOTA arm in seed-balanced order
    order_arms = (ARM_V280, ARM_V290) if seed % 2 == 0 else (ARM_V290, ARM_V280)
    for arm in order_arms:
        begin = perf_counter()
        shop = Shop(make_instance(seed, width))
        search_start = perf_counter()
        if arm == ARM_V280:
            sched, _, tel = search_v280(shop, arm, search_start + budget)
        else:
            sched, tel = search_v290(shop, search_start + budget)
        search_elapsed = perf_counter() - search_start
        v_start = perf_counter()
        res = verify(shop, sched)
        verify_elapsed = perf_counter() - v_start
        assert res['objective'] == objective(shop, sched)
        arms[arm] = dict(
            **res, **tel,
            search_elapsed_s=search_elapsed,
            verify_elapsed_s=verify_elapsed,
            elapsed_s=perf_counter() - begin,
        )

    feasible = min(reference['objective'], *(arms[a]['objective'] for a in ARMS_V290))
    tight_lb = max(int(cp_bound), int(lb['tight']))
    for row in (reference, *arms.values()):
        row['certified_gap_percent'] = 100.0 * (row['objective'] - tight_lb) / max(1, row['objective'])
    return dict(
        seed=seed, W=width, cell=case['cell'], wall_s=perf_counter() - start,
        search_budget_s=budget, reference_budget_s=ref_budget, solver_threads=1,
        reference=reference, arms=arms, lower_bounds=lb, common_lower_bound=tight_lb,
        best_known_feasible=feasible,
        negative_bound_gaps=sum(r['objective'] < tight_lb for r in (reference, *arms.values())),
        v290_vs_v280_delta=arms[ARM_V290]['objective'] - arms[ARM_V280]['objective'],
        v290_vs_ref_delta=arms[ARM_V290]['objective'] - reference['objective'],
    )
