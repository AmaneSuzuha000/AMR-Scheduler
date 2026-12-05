"""Online & metaheuristic schedulers for non-nested bogie refurbishment (BMF-FJ & comparators)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from heapq import heappop, heappush
from bisect import insort
import random
import time
from typing import Any

import numpy as np
from scipy.optimize import linear_sum_assignment

from .model import (
    COMPONENTS,
    POOLED_COMPONENTS,
    SAFETY_CRITICAL_COMPONENTS,
    BogieAgent,
    BogieInstance,
    BogieJob,
    ExecutedLeg,
    JunctionCalendar,
    ScheduleResult,
    verify_schedule_integrity,
)

try:
    from ortools.sat.python import cp_model
except ImportError:  # pragma: no cover
    cp_model = None

# Precompute all 15 non-empty component subsets U ⊆ COMPONENTS for exact Hall-subset pricing
_COMPONENT_SUBSETS: tuple[frozenset[str], ...] = tuple(
    frozenset(COMPONENTS[idx] for idx in range(len(COMPONENTS)) if (mask >> idx) & 1)
    for mask in range(1, 1 << len(COMPONENTS))
)


def _assign_bay(bay_free: list[int], ready_s: int, dur_s: int) -> tuple[int, int, int]:
    bay_idx = min(range(len(bay_free)), key=lambda b: (bay_free[b], b))
    start_s = max(ready_s, bay_free[bay_idx])
    end_s = start_s + dur_s
    bay_free[bay_idx] = end_s
    return bay_idx, start_s, end_s


def _bay_finish_est(bay_free: list[int], ready_s: int, dur_s: int) -> int:
    b = min(bay_free)
    return max(ready_s, b) + dur_s


def _hall_opportunity_costs(
    inst: BogieInstance,
    now_s: int,
    agv_free_at: dict[int, int],
    pending_legs: list[dict[str, Any]],
    in_pipeline: list[dict[str, Any]],
) -> dict[tuple[int, str], float]:
    """Compute exact Hall-subset min-cut pressure and per-(agent, component) diversion penalties."""
    # Estimate upcoming transport demand per component (dimensionless leg counts)
    demand = {c: 0.0 for c in COMPONENTS}
    for item in pending_legs:
        comp = item["component"]
        demand[comp] += 1.0
    for proj in in_pipeline:
        comp = proj["component"]
        weight = 0.55 * max(0.25, 1.0 - max(0, proj["est_ready_s"] - now_s) / 900.0)
        demand[comp] += weight

    # Compute effective near-term supply per agent (1.0 if idle now, decaying over next 400s)
    supply_by_ag: dict[int, float] = {}
    for ag in inst.agents:
        wait = max(0, agv_free_at[ag.id] - now_s)
        supply_by_ag[ag.id] = max(0.0, 1.0 - wait / 450.0)

    # Pre-subset pressure sigma(U) = D(U) / (0.5 + S(N(U)))
    base_sigma: dict[frozenset[str], float] = {}
    neighborhood: dict[frozenset[str], frozenset[int]] = {}
    for sub in _COMPONENT_SUBSETS:
        n_u = frozenset(ag.id for ag in inst.agents if any(ag.vclass.permits(c) for c in sub))
        neighborhood[sub] = n_u
        d_u = sum(demand[c] for c in sub)
        s_u = sum(supply_by_ag[aid] for aid in n_u)
        base_sigma[sub] = d_u / (0.5 + s_u)

    costs: dict[tuple[int, str], float] = {}
    for ag in inst.agents:
        s_ag = max(0.4, supply_by_ag[ag.id])
        for comp in COMPONENTS:
            if not ag.vclass.permits(comp):
                continue
            max_delta = 0.0
            for sub in _COMPONENT_SUBSETS:
                if comp in sub or ag.id not in neighborhood[sub]:
                    continue
                d_u = sum(demand[c] for c in sub)
                if d_u <= 0.0:
                    continue
                s_u = sum(supply_by_ag[aid] for aid in neighborhood[sub])
                post = d_u / (0.5 + max(0.0, s_u - s_ag))
                delta = post - base_sigma[sub]
                if delta > max_delta:
                    max_delta = delta
            costs[(ag.id, comp)] = max_delta
    return costs


def _fork_join_credit(
    inst: BogieInstance,
    bogie: BogieJob,
    comp: str,
    phase: str,
    est_deliv_s: int,
    now_s: int,
    ret_delivered: dict[tuple[int, str], int],
    ref_free_est: dict[str, list[int]],
    leg_pending_est: dict[tuple[int, str], int],
    pool_surplus: dict[str, int],
) -> tuple[float, float]:
    """Return (fork_join_urgency_credit, effective_slack_s) accounting for Hybrid Kitting."""
    if phase == "out":
        rem_ref = bogie.refurb_s[comp]
        own_ret_eta = est_deliv_s + rem_ref + 95
    else:
        own_ret_eta = est_deliv_s

    if inst.kitting_mode == "HYBRID_KITTING" and comp in POOLED_COMPONENTS:
        # Pooled components help global pool stock rather than strictly pinning bogie i alone
        pool_relief = 1.0 if pool_surplus.get(comp, 0) <= 0 else 0.25
        eff_slack = float(bogie.due_s - bogie.asm_s - own_ret_eta)
        return 18.0 * pool_relief, eff_slack

    # Safety-critical or FULL_SERIAL_MATCHED: check sibling join frontier
    sib_etas = []
    relevant = COMPONENTS if inst.kitting_mode == "FULL_SERIAL_MATCHED" else tuple(SAFETY_CRITICAL_COMPONENTS)
    for sib in relevant:
        if sib == comp:
            continue
        if (bogie.id, sib) in ret_delivered:
            sib_etas.append(ret_delivered[(bogie.id, sib)])
        elif (bogie.id, sib) in leg_pending_est:
            sib_etas.append(leg_pending_est[(bogie.id, sib)])
        else:
            sib_etas.append(_bay_finish_est(ref_free_est[sib], now_s, bogie.refurb_s[sib]) + 95)

    max_sib = max(sib_etas, default=now_s)
    # Critical-path sensitivity to delaying this branch by 90s
    cp_now = max(max_sib, own_ret_eta)
    cp_delayed = max(max_sib, own_ret_eta + 90)
    delta_join = max(0, cp_delayed - cp_now)
    eff_slack = float(bogie.due_s - bogie.asm_s - cp_now)
    slack_boost = 1.45 if eff_slack < 240 else (1.15 if eff_slack < 600 else 1.0)
    return 0.65 * delta_join * slack_boost, eff_slack


def _nested_scarcity_penalty(agent: BogieAgent, comp: str) -> float:
    """Deliberately replicate legacy monotone-nested scarcity ranking (Heavy > Medium > Light)."""
    if agent.vclass.name in ("Frame_AGV", "Universal_Heavy_AGV", "Nested_Heavy"):
        tier = 3
    elif agent.vclass.name in ("Wheelset_AGV", "Flex_Medium_AGV", "Nested_Medium"):
        tier = 2
    else:
        tier = 1
    comp_weight = {"frame": 3, "wheelset": 2, "axlebox": 1, "brake_rigging": 1}[comp]
    # Penalize assigning higher legacy tier to lower payload tier; ignores non-nested bridges!
    return 95.0 * max(0, tier - comp_weight)


def _rolling_milp_order(
    inst: BogieInstance,
    now_s: int,
    pending_legs: list[dict[str, Any]],
    agv_free_at: dict[int, int],
    cal: JunctionCalendar,
    time_budget_s: float = 0.04,
) -> list[tuple[int, dict[str, Any], int]]:
    """Receding-horizon CP-SAT dispatch over the currently released queue of pending legs."""
    if cp_model is None or not pending_legs:
        return []
    sub_legs = sorted(pending_legs, key=lambda x: (x["due_s"], x["ready_s"], x["bogie_id"]))[:12]
    free_agents = [a for a in inst.agents if agv_free_at[a.id] <= now_s]
    if not free_agents:
        return []

    m = cp_model.CpModel()
    h_end = now_s + 2400
    agv_ivs: dict[int, list[Any]] = defaultdict(list)
    junc_ivs: dict[str, list[Any]] = defaultdict(list)
    choices: list[tuple[int, dict[str, Any], Any, Any, Any]] = []
    obj_terms = []

    for leg_idx, item in enumerate(sub_legs):
        pres = []
        comp = item["component"]
        ph = item["phase"]
        jid_b = item["bogie_id"]
        for ag in free_agents:
            spec = inst.leg_table.get((ag.id, jid_b, comp, ph))
            if spec is None:
                continue
            earliest_d = cal.earliest_feasible_depart(spec, max(now_s, agv_free_at[ag.id]))
            if earliest_d + spec.total_s > h_end:
                continue
            p = m.NewBoolVar(f"r_{leg_idx}_{ag.id}")
            dep = m.NewIntVar(earliest_d, h_end, f"rd_{leg_idx}_{ag.id}")
            end = m.NewIntVar(earliest_d, h_end + spec.total_s, f"re_{leg_idx}_{ag.id}")
            m.Add(end == dep + spec.total_s)
            iv = m.NewOptionalIntervalVar(dep, spec.total_s, end, p, f"riv_{leg_idx}_{ag.id}")
            agv_ivs[ag.id].append(iv)
            for jname, o0, o1 in spec.junction_windows:
                js = m.NewIntVar(earliest_d, h_end + o0, f"rjs_{leg_idx}_{ag.id}_{jname}")
                je = m.NewIntVar(earliest_d, h_end + o1, f"rje_{leg_idx}_{ag.id}_{jname}")
                m.Add(js == dep + o0)
                m.Add(je == dep + o1)
                junc_ivs[jname].append(m.NewOptionalIntervalVar(js, o1 - o0, je, p, f"rjiv_{leg_idx}_{ag.id}_{jname}"))
            pres.append(p)
            choices.append((ag.id, item, p, dep, spec))
            # Minimize projected slack consumption + prefer assigning eligible urgent legs now
            tard_pen = max(0, (earliest_d + spec.deliver_offset_s) - item["due_s"])
            obj_terms.append((1000 - tard_pen - (earliest_d - now_s)) * p)
        if pres:
            m.AddAtMostOne(pres)

    for ivs in agv_ivs.values():
        if ivs:
            m.AddNoOverlap(ivs)
    for ivs in junc_ivs.values():
        if ivs:
            m.AddNoOverlap(ivs)
    if not choices:
        return []
    m.Maximize(sum(obj_terms))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_budget_s)
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 42
    st = solver.Solve(m)
    if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return []
    out: list[tuple[int, dict[str, Any], int]] = []
    for aid, item, p, dep, _ in choices:
        if solver.Value(p):
            out.append((aid, item, solver.Value(dep)))
    return out


def _simulate_core(
    inst: BogieInstance,
    method: str,
    *,
    priority_bias: dict[tuple[int, str, str], float] | None = None,
) -> ScheduleResult:
    """Deterministic discrete-event simulator parameterized by dispatch method."""
    t0 = time.perf_counter()
    cal = JunctionCalendar()
    jobs_by_id = {j.id: j for j in inst.jobs}

    dis_bay_free = [0] * inst.disasm_bays
    asm_bay_free = [0] * inst.asm_bays
    ref_bay_free = {comp: [0] * inst.refurb_bays[comp] for comp in COMPONENTS}

    dis_map: dict[int, tuple[int, int, int]] = {}
    ref_map: dict[tuple[int, str], tuple[int, int, int]] = {}
    asm_map: dict[int, tuple[int, int, int]] = {}
    executed: list[ExecutedLeg] = []

    agv_free_at = {a.id: 0 for a in inst.agents}
    ret_delivered: dict[tuple[int, str], int] = {}
    pool_stocks: dict[str, list[tuple[int, int]]] = {c: [] for c in POOLED_COMPONENTS}
    pool_assignments: dict[tuple[int, str], int] = {}
    asm_done_bogies: set[int] = set()
    waiting_for_asm: set[int] = set()
    pending_legs: list[dict[str, Any]] = []
    pipeline_meta: dict[tuple[int, str, str], dict[str, Any]] = {}

    events: list[tuple[int, int, str, Any]] = []
    seq = 0

    def push(ts: int, kind: str, payload: Any) -> None:
        nonlocal seq
        seq += 1
        heappush(events, (int(ts), seq, kind, payload))

    for j in inst.jobs:
        push(j.release_s, "BOGIE_ARRIVE", j.id)

    def _try_reassemble(now_s: int) -> None:
        changed = True
        while changed:
            changed = False
            candidates = []
            for jid in sorted(waiting_for_asm, key=lambda b: (jobs_by_id[b].due_s, b)):
                j = jobs_by_id[jid]
                if inst.kitting_mode == "FULL_SERIAL_MATCHED":
                    if all((jid, c) in ret_delivered for c in COMPONENTS):
                        ready = max(ret_delivered[(jid, c)] for c in COMPONENTS)
                        candidates.append((ready, j.due_s, jid))
                else:
                    if all((jid, c) in ret_delivered for c in SAFETY_CRITICAL_COMPONENTS):
                        if all(len(pool_stocks[c]) > 0 for c in POOLED_COMPONENTS):
                            crit_ready = max(ret_delivered[(jid, c)] for c in SAFETY_CRITICAL_COMPONENTS)
                            pool_ready = max(pool_stocks[c][0][0] for c in POOLED_COMPONENTS)
                            candidates.append((max(crit_ready, pool_ready), j.due_s, jid))
            if not candidates:
                break
            candidates.sort(key=lambda x: (max(now_s, x[0]), x[1], x[2]))
            _, _, jid = candidates[0]
            j = jobs_by_id[jid]
            if inst.kitting_mode == "FULL_SERIAL_MATCHED":
                ready = max(ret_delivered[(jid, c)] for c in COMPONENTS)
            else:
                crit_ready = max(ret_delivered[(jid, c)] for c in SAFETY_CRITICAL_COMPONENTS)
                pooled_ready = []
                for c in sorted(POOLED_COMPONENTS):
                    r_t, sup_id = pool_stocks[c].pop(0)
                    pool_assignments[(jid, c)] = sup_id
                    pooled_ready.append(r_t)
                ready = max(crit_ready, *pooled_ready)
            waiting_for_asm.remove(jid)
            asm_done_bogies.add(jid)
            bay_idx, s_asm, e_asm = _assign_bay(asm_bay_free, max(now_s, ready), j.asm_s)
            asm_map[jid] = (bay_idx, s_asm, e_asm)
            changed = True

    def _commit_leg(ag: BogieAgent, item: dict[str, Any], depart_s: int) -> None:
        spec = inst.leg_table[(ag.id, item["bogie_id"], item["component"], item["phase"])]
        cal.reserve(spec, depart_s)
        deliv_s = depart_s + spec.deliver_offset_s
        home_s = depart_s + spec.total_s
        agv_free_at[ag.id] = home_s
        jwins = tuple((jid, depart_s + o0, depart_s + o1) for jid, o0, o1 in spec.junction_windows)
        executed.append(
            ExecutedLeg(
                bogie_id=item["bogie_id"],
                component=item["component"],
                phase=item["phase"],
                agent_id=ag.id,
                vclass=ag.vclass.name,
                ready_s=item["ready_s"],
                depart_s=depart_s,
                deliver_s=deliv_s,
                home_s=home_s,
                junction_windows=jwins,
            )
        )
        pipeline_meta.pop((item["bogie_id"], item["component"], item["phase"]), None)
        push(deliv_s, "LEG_DELIVERED", (item["bogie_id"], item["component"], item["phase"], deliv_s))
        push(home_s, "AGV_FREE", ag.id)

    def _dispatch_epoch(now_s: int) -> None:
        idle_agents = [a for a in inst.agents if agv_free_at[a.id] <= now_s]
        if not idle_agents or not pending_legs:
            return

        if method == "EDD_Dispatch":
            # Sort strictly by due_s -> ready_s -> bogie_id -> critical comp
            order = sorted(
                pending_legs,
                key=lambda x: (
                    x["due_s"] + (priority_bias.get((x["bogie_id"], x["component"], x["phase"]), 0.0) if priority_bias else 0.0),
                    x["ready_s"],
                    x["bogie_id"],
                    0 if x["component"] in SAFETY_CRITICAL_COMPONENTS else 1,
                ),
            )
            remaining = []
            free_set = {a.id: a for a in idle_agents}
            next_wake: int | None = None
            for item in order:
                cands = []
                for aid, ag in free_set.items():
                    spec = inst.leg_table.get((aid, item["bogie_id"], item["component"], item["phase"]))
                    if spec is None:
                        continue
                    dep = cal.earliest_feasible_depart(spec, max(now_s, item["ready_s"]))
                    cands.append((dep, dep + spec.deliver_offset_s, aid))
                if not cands:
                    remaining.append(item)
                    continue
                best_dep, _, best_aid = min(cands)
                if best_dep == now_s or not remaining:
                    # Prefer immediate departures; if all delayed, schedule retry at earliest clear time unless nothing can move
                    if best_dep == now_s:
                        _commit_leg(free_set.pop(best_aid), item, best_dep)
                    else:
                        next_wake = best_dep if next_wake is None else min(next_wake, best_dep)
                        remaining.append(item)
                else:
                    next_wake = best_dep if next_wake is None else min(next_wake, best_dep)
                    remaining.append(item)
            pending_legs[:] = remaining
            if next_wake is not None and pending_legs and free_set:
                push(next_wake, "EPOCH_RETRY", None)
            return

        if method == "Rolling_MILP":
            picks = _rolling_milp_order(inst, now_s, pending_legs, agv_free_at, cal)
            picked_keys = set()
            agents_by_id = {a.id: a for a in idle_agents}
            for aid, item, _dep_hint in picks:
                key = (item["bogie_id"], item["component"], item["phase"])
                if key in picked_keys or aid not in agents_by_id:
                    continue
                spec = inst.leg_table[(aid, item["bogie_id"], item["component"], item["phase"])]
                true_dep = cal.earliest_feasible_depart(spec, max(now_s, item["ready_s"], agv_free_at[aid]))
                if true_dep <= now_s + 5:
                    _commit_leg(agents_by_id.pop(aid), item, true_dep)
                    picked_keys.add(key)
            if picked_keys:
                pending_legs[:] = [it for it in pending_legs if (it["bogie_id"], it["component"], it["phase"]) not in picked_keys]
            if not pending_legs or not agents_by_id:
                return
            idle_agents = list(agents_by_id.values())

        # Iterative junction-safe Hungarian matching: zero agents stranded by batch junction contention
        earliest_future: int | None = None
        remaining_agents = list(idle_agents)
        while remaining_agents and pending_legs:
            in_pipe = list(pipeline_meta.values())
            hall_costs = _hall_opportunity_costs(inst, now_s, agv_free_at, pending_legs, in_pipe) if method in ("BMF_FJ", "BMF_FJ_NoFJ") else {}
            pool_surplus = {c: len(pool_stocks[c]) for c in POOLED_COMPONENTS}
            leg_pending_est = {
                (it["bogie_id"], it["component"]): (
                    it["ready_s"]
                    + (180 + jobs_by_id[it["bogie_id"]].refurb_s[it["component"]] if it["phase"] == "out" else 80)
                )
                for it in pending_legs
            }

            n_a = len(remaining_agents)
            n_l = len(pending_legs)
            BIG = 1e9
            cost_mat = np.full((n_a, n_l + n_a), BIG, dtype=np.float64)
            for i_a in range(n_a):
                cost_mat[i_a, n_l + i_a] = 0.0

            min_travel_by_leg = [
                min(
                    (
                        inst.leg_table[(a.id, it["bogie_id"], it["component"], it["phase"])].deliver_offset_s
                        for a in inst.agents
                        if (a.id, it["bogie_id"], it["component"], it["phase"]) in inst.leg_table
                    ),
                    default=0,
                )
                for it in pending_legs
            ]

            feasible_now = 0
            for i_a, ag in enumerate(remaining_agents):
                for i_l, item in enumerate(pending_legs):
                    jid_b, comp, ph = item["bogie_id"], item["component"], item["phase"]
                    spec = inst.leg_table.get((ag.id, jid_b, comp, ph))
                    if spec is None:
                        continue
                    dep = cal.earliest_feasible_depart(spec, max(now_s, item["ready_s"], agv_free_at[ag.id]))
                    if dep > now_s:
                        earliest_future = dep if earliest_future is None else min(earliest_future, dep)
                        continue
                    feasible_now += 1
                    deliv = dep + spec.deliver_offset_s
                    j = jobs_by_id[jid_b]
                    travel_dur = float(spec.deliver_offset_s)
                    excess_travel = float(spec.deliver_offset_s - min_travel_by_leg[i_l])
                    fj_credit, eff_slack = _fork_join_credit(
                        inst, j, comp, ph, deliv, now_s, ret_delivered, ref_bay_free, leg_pending_est, pool_surplus
                    )
                    if method == "BMF_FJ_NoFJ":
                        fj_credit = 0.0
                    urg_mult = 1.0 + 3.0 * min(2.5, max(0.0, (400.0 - eff_slack) / 400.0)) + (
                        0.6 if fj_credit > 0.0 else 0.0
                    )
                    wait_age = float(max(0, now_s - item["ready_s"]))
                    if method == "Nested_SG_LADP":
                        opp = _nested_scarcity_penalty(ag, comp)
                    elif method == "BMF_FJ_NoHall":
                        opp = 0.0
                    else:
                        opp = 350.0 * hall_costs.get((ag.id, comp), 0.0)
                    score = (
                        -1_000_000.0
                        + 15.0 * float(item["due_s"] - now_s)
                        + 1.0 * travel_dur
                        + urg_mult * excess_travel
                        - 1.5 * fj_credit
                        - 2.0 * wait_age
                        + opp
                    )
                    cost_mat[i_a, i_l] = score

            if feasible_now == 0:
                break

            rows, cols = linear_sum_assignment(cost_mat)
            chosen_pairs = sorted(
                ((cost_mat[r, c], r, c) for r, c in zip(rows, cols) if c < n_l and cost_mat[r, c] < BIG),
                key=lambda x: x[0],
            )
            if not chosen_pairs:
                break

            committed_any = False
            committed_agents: set[int] = set()
            committed_legs: set[int] = set()
            for _, r, c in chosen_pairs:
                ag = remaining_agents[r]
                item = pending_legs[c]
                spec = inst.leg_table[(ag.id, item["bogie_id"], item["component"], item["phase"])]
                true_dep = cal.earliest_feasible_depart(spec, max(now_s, item["ready_s"], agv_free_at[ag.id]))
                if true_dep == now_s:
                    _commit_leg(ag, item, true_dep)
                    committed_agents.add(ag.id)
                    committed_legs.add(c)
                    committed_any = True
                else:
                    earliest_future = true_dep if earliest_future is None else min(earliest_future, true_dep)
            if not committed_any:
                break
            remaining_agents = [a for a in remaining_agents if a.id not in committed_agents]
            pending_legs[:] = [it for idx, it in enumerate(pending_legs) if idx not in committed_legs]

        if pending_legs and remaining_agents:
            if earliest_future is not None and earliest_future > now_s:
                push(earliest_future, "EPOCH_RETRY", None)
            elif method in ("BMF_FJ", "BMF_FJ_NoFJ"):
                push(now_s + 20, "EPOCH_RETRY", None)

    while events:
        t = events[0][0]
        batch = []
        while events and events[0][0] == t:
            _, _, kind, payload = heappop(events)
            batch.append((kind, payload))

        for kind, payload in batch:
            if kind == "BOGIE_ARRIVE":
                jid = payload
                j = jobs_by_id[jid]
                bay_idx, ds, de = _assign_bay(dis_bay_free, max(t, j.release_s), j.disasm_s)
                dis_map[jid] = (bay_idx, ds, de)
                for comp in COMPONENTS:
                    pipeline_meta[(jid, comp, "out")] = {"component": comp, "est_ready_s": de}
                push(de, "DISASM_DONE", jid)
            elif kind == "DISASM_DONE":
                jid = payload
                j = jobs_by_id[jid]
                for comp in COMPONENTS:
                    pending_legs.append(
                        {
                            "bogie_id": jid,
                            "component": comp,
                            "phase": "out",
                            "ready_s": dis_map[jid][2],
                            "due_s": j.due_s,
                        }
                    )
                    pipeline_meta[(jid, comp, "ret")] = {
                        "component": comp,
                        "est_ready_s": dis_map[jid][2] + 95 + j.refurb_s[comp],
                    }
            elif kind == "LEG_DELIVERED":
                jid, comp, ph, deliv_s = payload
                j = jobs_by_id[jid]
                if ph == "out":
                    rb, rs, re = _assign_bay(ref_bay_free[comp], deliv_s, j.refurb_s[comp])
                    ref_map[(jid, comp)] = (rb, rs, re)
                    pipeline_meta[(jid, comp, "ret")] = {"component": comp, "est_ready_s": re}
                    push(re, "REFURB_DONE", (jid, comp))
                else:
                    ret_delivered[(jid, comp)] = deliv_s
                    if inst.kitting_mode == "HYBRID_KITTING" and comp in POOLED_COMPONENTS:
                        insort(pool_stocks[comp], (deliv_s, jid))
                    if jid not in asm_done_bogies:
                        waiting_for_asm.add(jid)
            elif kind == "REFURB_DONE":
                jid, comp = payload
                j = jobs_by_id[jid]
                pending_legs.append(
                    {
                        "bogie_id": jid,
                        "component": comp,
                        "phase": "ret",
                        "ready_s": ref_map[(jid, comp)][2],
                        "due_s": j.due_s,
                    }
                )
            elif kind in ("AGV_FREE", "EPOCH_RETRY"):
                pass

        _try_reassemble(t)
        _dispatch_epoch(t)

    _try_reassemble(max([e for _, _, e in asm_map.values()] + list(ret_delivered.values()) + [0]))

    elapsed = time.perf_counter() - t0
    tot_tard = sum(max(0, asm_map[j.id][2] - j.due_s) for j in inst.jobs) if len(asm_map) == len(inst.jobs) else 10**9
    mkspan = max((asm_map[j.id][2] for j in inst.jobs), default=0) if len(asm_map) == len(inst.jobs) else inst.horizon_s
    on_time = (
        sum(1 for j in inst.jobs if j.id in asm_map and asm_map[j.id][2] <= j.due_s) / len(inst.jobs)
    )
    obj = 100 * tot_tard + mkspan
    draft = ScheduleResult(
        method=method,
        instance_name=inst.name,
        kitting_mode=inst.kitting_mode,
        fleet_structure=inst.fleet_structure,
        disasm_intervals=dis_map,
        refurb_intervals=ref_map,
        asm_intervals=asm_map,
        executed_legs=tuple(executed),
        pool_assignments=pool_assignments,
        total_tardiness_s=tot_tard,
        makespan_s=mkspan,
        on_time_rate=on_time,
        completed_bogies=len(asm_map),
        objective_value=obj,
        wall_s=elapsed,
        integrity_errors=(),
    )
    errs = verify_schedule_integrity(inst, draft)
    return replace(draft, integrity_errors=errs)


def _solve_ga_memetic(inst: BogieInstance, *, pop_size: int = 16, gens: int = 18) -> ScheduleResult:
    """Seeded Genetic + Memetic local-swap priority-key baseline evaluated on exact simulator."""
    t0 = time.perf_counter()
    rng = random.Random(inst.seed + 1337)
    keys = [(j.id, comp, ph) for j in inst.jobs for comp in COMPONENTS for ph in ("out", "ret")]

    def _eval(vec: list[float]) -> ScheduleResult:
        bias = dict(zip(keys, vec))
        return _simulate_core(inst, "EDD_Dispatch", priority_bias=bias)

    zero_vec = [0.0] * len(keys)
    pop: list[tuple[int, list[float], ScheduleResult]] = []
    base = _eval(zero_vec)
    pop.append((base.objective_value, zero_vec, base))
    for _ in range(pop_size - 1):
        v = [rng.uniform(-400.0, 400.0) for _ in keys]
        res = _eval(v)
        pop.append((res.objective_value, v, res))

    for _ in range(gens):
        pop.sort(key=lambda x: x[0])
        elites = pop[:4]
        children: list[tuple[int, list[float], ScheduleResult]] = list(elites)
        while len(children) < pop_size:
            p1 = elites[rng.randrange(len(elites))][1]
            p2 = pop[rng.randrange(len(pop) // 2)][1]
            child = [
                (p1[k] if rng.random() < 0.5 else p2[k]) + (rng.uniform(-120.0, 120.0) if rng.random() < 0.15 else 0.0)
                for k in range(len(keys))
            ]
            r = _eval(child)
            children.append((r.objective_value, child, r))
        pop = children

    pop.sort(key=lambda x: x[0])
    best_obj, best_v, best_res = pop[0]
    # 1-swap memetic polish on top bogies
    for _ in range(8):
        cand = list(best_v)
        i1, i2 = rng.sample(range(len(keys)), 2)
        cand[i1], cand[i2] = cand[i2], cand[i1]
        r = _eval(cand)
        if r.objective_value < best_obj:
            best_obj, best_v, best_res = r.objective_value, cand, r

    elapsed = time.perf_counter() - t0
    return replace(best_res, method="GA_Memetic", wall_s=elapsed)


def simulate_bogie_instance(inst: BogieInstance, method: str) -> ScheduleResult:
    """Run any supported P5 scheduler identically against ``BogieInstance``."""
    if method == "GA_Memetic":
        return _solve_ga_memetic(inst)
    return _simulate_core(inst, method)
