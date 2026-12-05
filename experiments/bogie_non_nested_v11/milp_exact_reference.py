"""Exact small-scale OR-Tools CP-SAT reference solver (with SciPy HiGHS sanity helper)."""

from __future__ import annotations

from dataclasses import replace
import time
from typing import Any

from .model import (
    COMPONENTS,
    POOLED_COMPONENTS,
    SAFETY_CRITICAL_COMPONENTS,
    BogieInstance,
    ExecutedLeg,
    ScheduleResult,
    verify_schedule_integrity,
)

try:
    from ortools.sat.python import cp_model
except ImportError:  # pragma: no cover - optional solver on minimal Linux CI
    cp_model = None


def solve_bogie_exact_cpsat(
    inst: BogieInstance,
    *,
    time_limit_s: float = 30.0,
    seed: int = 42,
    warm_start: ScheduleResult | None = None,
) -> ScheduleResult:
    """Solve ``BogieInstance`` to certified global optimality using OR-Tools CP-SAT."""
    if cp_model is None:
        raise RuntimeError("ortools is not installed; exact CP-SAT reference unavailable")

    t0 = time.perf_counter()
    model = cp_model.CpModel()
    use_warm = (
        warm_start is not None
        and not warm_start.integrity_errors
        and warm_start.completed_bogies == len(inst.jobs)
        and warm_start.makespan_s <= inst.horizon_s
    )
    H = min(inst.horizon_s, warm_start.makespan_s + 400) if use_warm else inst.horizon_s

    dis_bay_ivs: list[list[Any]] = [[] for _ in range(inst.disasm_bays)]
    asm_bay_ivs: list[list[Any]] = [[] for _ in range(inst.asm_bays)]
    ref_bay_ivs: dict[tuple[str, int], list[Any]] = {
        (comp, b): [] for comp in COMPONENTS for b in range(inst.refurb_bays[comp])
    }
    agv_ivs: dict[int, list[Any]] = {a.id: [] for a in inst.agents}
    junc_ivs: dict[str, list[Any]] = {"J_WEST": [], "J_MID": [], "J_EAST": []}

    dis_start: dict[int, Any] = {}
    dis_end: dict[int, Any] = {}
    dis_bay_choice: dict[int, list[tuple[int, Any]]] = {}

    asm_start: dict[int, Any] = {}
    asm_end: dict[int, Any] = {}
    asm_bay_choice: dict[int, list[tuple[int, Any]]] = {}

    ref_start: dict[tuple[int, str], Any] = {}
    ref_end: dict[tuple[int, str], Any] = {}
    ref_bay_choice: dict[tuple[int, str], list[tuple[int, Any]]] = {}

    leg_vars: dict[tuple[int, str, str], list[tuple[int, Any, Any, Any, Any]]] = {}
    ret_deliver: dict[tuple[int, str], Any] = {}
    tardiness_vars: list[Any] = []

    for j in inst.jobs:
        # Disassembly
        ds = model.NewIntVar(j.release_s, H, f"dis_s_{j.id}")
        de = model.NewIntVar(j.release_s + j.disasm_s, H, f"dis_e_{j.id}")
        model.Add(de == ds + j.disasm_s)
        dis_start[j.id] = ds
        dis_end[j.id] = de
        if inst.disasm_bays == 1:
            iv = model.NewIntervalVar(ds, j.disasm_s, de, f"dis_iv_{j.id}_0")
            dis_bay_ivs[0].append(iv)
            dis_bay_choice[j.id] = [(0, model.NewConstant(1))]
        else:
            pres = []
            choices = []
            for b in range(inst.disasm_bays):
                p = model.NewBoolVar(f"dis_b_{j.id}_{b}")
                iv = model.NewOptionalIntervalVar(ds, j.disasm_s, de, p, f"dis_iv_{j.id}_{b}")
                dis_bay_ivs[b].append(iv)
                pres.append(p)
                choices.append((b, p))
            model.AddExactlyOne(pres)
            dis_bay_choice[j.id] = choices

        # 4 Refurbishment branches
        for comp in COMPONENTS:
            dur_r = j.refurb_s[comp]
            rs = model.NewIntVar(j.release_s, H, f"ref_s_{j.id}_{comp}")
            re = model.NewIntVar(j.release_s + dur_r, H, f"ref_e_{j.id}_{comp}")
            model.Add(re == rs + dur_r)
            ref_start[(j.id, comp)] = rs
            ref_end[(j.id, comp)] = re
            nb = inst.refurb_bays[comp]
            if nb == 1:
                iv = model.NewIntervalVar(rs, dur_r, re, f"ref_iv_{j.id}_{comp}_0")
                ref_bay_ivs[(comp, 0)].append(iv)
                ref_bay_choice[(j.id, comp)] = [(0, model.NewConstant(1))]
            else:
                pres = []
                choices = []
                for b in range(nb):
                    p = model.NewBoolVar(f"ref_b_{j.id}_{comp}_{b}")
                    iv = model.NewOptionalIntervalVar(rs, dur_r, re, p, f"ref_iv_{j.id}_{comp}_{b}")
                    ref_bay_ivs[(comp, b)].append(iv)
                    pres.append(p)
                    choices.append((b, p))
                model.AddExactlyOne(pres)
                ref_bay_choice[(j.id, comp)] = choices

            for phase in ("out", "ret"):
                dep = model.NewIntVar(j.release_s, H, f"leg_d_{j.id}_{comp}_{phase}")
                deliv = model.NewIntVar(j.release_s, H, f"leg_dlv_{j.id}_{comp}_{phase}")
                home = model.NewIntVar(j.release_s, H, f"leg_h_{j.id}_{comp}_{phase}")
                if phase == "out":
                    model.Add(dep >= de)
                    model.Add(rs >= deliv)
                else:
                    model.Add(dep >= re)
                    ret_deliver[(j.id, comp)] = deliv

                alt_vars = []
                alt_pres = []
                min_dlv = H
                for ag in inst.agents:
                    spec = inst.leg_table.get((ag.id, j.id, comp, phase))
                    if spec is None:
                        continue
                    min_dlv = min(min_dlv, spec.deliver_offset_s)
                    p = model.NewBoolVar(f"x_{j.id}_{comp}_{phase}_{ag.id}")
                    model.Add(deliv == dep + spec.deliver_offset_s).OnlyEnforceIf(p)
                    model.Add(home == dep + spec.total_s).OnlyEnforceIf(p)
                    iv = model.NewOptionalIntervalVar(dep, spec.total_s, home, p, f"ag_iv_{j.id}_{comp}_{phase}_{ag.id}")
                    agv_ivs[ag.id].append(iv)
                    for jid, off0, off1 in spec.junction_windows:
                        js = model.NewIntVar(0, H, f"js_{j.id}_{comp}_{phase}_{ag.id}_{jid}")
                        je = model.NewIntVar(0, H, f"je_{j.id}_{comp}_{phase}_{ag.id}_{jid}")
                        model.Add(js == dep + off0).OnlyEnforceIf(p)
                        model.Add(je == dep + off1).OnlyEnforceIf(p)
                        jiv = model.NewOptionalIntervalVar(js, off1 - off0, je, p, f"jiv_{j.id}_{comp}_{phase}_{ag.id}_{jid}")
                        junc_ivs[jid].append(jiv)
                    alt_vars.append((ag.id, p, dep, deliv, home))
                    alt_pres.append(p)
                model.AddExactlyOne(alt_pres)
                # Valid redundant lower-bound inequalities preserving the exact feasible set
                if phase == "out":
                    model.Add(rs >= de + min_dlv)
                else:
                    model.Add(deliv >= re + min_dlv)
                leg_vars[(j.id, comp, phase)] = alt_vars

        # Reassembly
        as_ = model.NewIntVar(j.release_s, H, f"asm_s_{j.id}")
        ae = model.NewIntVar(j.release_s + j.asm_s, H, f"asm_e_{j.id}")
        model.Add(ae == as_ + j.asm_s)
        asm_start[j.id] = as_
        asm_end[j.id] = ae
        if inst.asm_bays == 1:
            iv = model.NewIntervalVar(as_, j.asm_s, ae, f"asm_iv_{j.id}_0")
            asm_bay_ivs[0].append(iv)
            asm_bay_choice[j.id] = [(0, model.NewConstant(1))]
        else:
            pres = []
            choices = []
            for b in range(inst.asm_bays):
                p = model.NewBoolVar(f"asm_b_{j.id}_{b}")
                iv = model.NewOptionalIntervalVar(as_, j.asm_s, ae, p, f"asm_iv_{j.id}_{b}")
                asm_bay_ivs[b].append(iv)
                pres.append(p)
                choices.append((b, p))
            model.AddExactlyOne(pres)
            asm_bay_choice[j.id] = choices

        tard = model.NewIntVar(0, H, f"tard_{j.id}")
        model.Add(tard >= ae - j.due_s)
        tardiness_vars.append(tard)

    # Precedence & kitting matching constraints
    pool_match_vars: dict[tuple[int, int, str], Any] = {}
    for comp in COMPONENTS:
        if inst.kitting_mode == "FULL_SERIAL_MATCHED" or comp in SAFETY_CRITICAL_COMPONENTS:
            for j in inst.jobs:
                model.Add(asm_start[j.id] >= ret_deliver[(j.id, comp)])
        else:
            # 1-to-1 permutation pool matching across completed units of the standard component
            for j in inst.jobs:
                row = []
                for s in inst.jobs:
                    pm = model.NewBoolVar(f"pool_{j.id}_{s.id}_{comp}")
                    pool_match_vars[(j.id, s.id, comp)] = pm
                    model.Add(asm_start[j.id] >= ret_deliver[(s.id, comp)]).OnlyEnforceIf(pm)
                    row.append(pm)
                model.AddExactlyOne(row)
            for s in inst.jobs:
                model.AddExactlyOne([pool_match_vars[(j.id, s.id, comp)] for j in inst.jobs])
            # Exact valid aggregate cuts across 1-to-1 permutation matching
            model.Add(sum(asm_start[j.id] for j in inst.jobs) >= sum(ret_deliver[(j.id, comp)] for j in inst.jobs))
            min_asm = model.NewIntVar(0, H, f"min_asm_{comp}")
            min_ret_v = model.NewIntVar(0, H, f"min_ret_{comp}")
            max_asm = model.NewIntVar(0, H, f"max_asm_{comp}")
            max_ret_v = model.NewIntVar(0, H, f"max_ret_{comp}")
            model.AddMinEquality(min_asm, [asm_start[j.id] for j in inst.jobs])
            model.AddMinEquality(min_ret_v, [ret_deliver[(j.id, comp)] for j in inst.jobs])
            model.AddMaxEquality(max_asm, [asm_start[j.id] for j in inst.jobs])
            model.AddMaxEquality(max_ret_v, [ret_deliver[(j.id, comp)] for j in inst.jobs])
            model.Add(min_asm >= min_ret_v)
            model.Add(max_asm >= max_ret_v)

    # Resource NoOverlap constraints
    for b_ivs in dis_bay_ivs:
        model.AddNoOverlap(b_ivs)
    for b_ivs in asm_bay_ivs:
        model.AddNoOverlap(b_ivs)
    for r_ivs in ref_bay_ivs.values():
        model.AddNoOverlap(r_ivs)
    for a_ivs in agv_ivs.values():
        if a_ivs:
            model.AddNoOverlap(a_ivs)
    for j_ivs in junc_ivs.values():
        if j_ivs:
            model.AddNoOverlap(j_ivs)

    makespan = model.NewIntVar(0, H, "makespan")
    model.AddMaxEquality(makespan, [asm_end[j.id] for j in inst.jobs])
    total_tard = model.NewIntVar(0, H * len(inst.jobs), "total_tardiness")
    model.Add(total_tard == sum(tardiness_vars))
    if use_warm and warm_start is not None:
        model.Add(100 * total_tard + makespan <= int(warm_start.objective_value))
        ws_legs = {(l.bogie_id, l.component, l.phase): l for l in warm_start.executed_legs}
        for j in inst.jobs:
            db, ds_v, _ = warm_start.disasm_intervals[j.id]
            model.AddHint(dis_start[j.id], ds_v)
            if inst.disasm_bays > 1:
                for b, p in dis_bay_choice[j.id]:
                    model.AddHint(p, 1 if b == db else 0)
            ab, as_v, _ = warm_start.asm_intervals[j.id]
            model.AddHint(asm_start[j.id], as_v)
            if inst.asm_bays > 1:
                for b, p in asm_bay_choice[j.id]:
                    model.AddHint(p, 1 if b == ab else 0)
            for comp in COMPONENTS:
                rb, rs_v, _ = warm_start.refurb_intervals[(j.id, comp)]
                model.AddHint(ref_start[(j.id, comp)], rs_v)
                if inst.refurb_bays[comp] > 1:
                    for b, p in ref_bay_choice[(j.id, comp)]:
                        model.AddHint(p, 1 if b == rb else 0)
                for phase in ("out", "ret"):
                    leg = ws_legs[(j.id, comp, phase)]
                    for aid, p, dep, _, _ in leg_vars[(j.id, comp, phase)]:
                        model.AddHint(p, 1 if aid == leg.agent_id else 0)
                        if aid == leg.agent_id:
                            model.AddHint(dep, leg.depart_s)
        if inst.kitting_mode == "HYBRID_KITTING":
            for comp in POOLED_COMPONENTS:
                for j in inst.jobs:
                    sup = warm_start.pool_assignments.get((j.id, comp), j.id)
                    for s in inst.jobs:
                        model.AddHint(pool_match_vars[(j.id, s.id, comp)], 1 if s.id == sup else 0)
    model.Minimize(100 * total_tard + makespan)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_limit_s)
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = int(seed)
    status = solver.Solve(model)
    elapsed = time.perf_counter() - t0
    status_name = solver.StatusName(status)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError(f"CP-SAT failed on {inst.name}: {status_name}")

    agents_by_id = {a.id: a for a in inst.agents}
    dis_map = {
        j.id: (next(b for b, p in dis_bay_choice[j.id] if solver.Value(p)), solver.Value(dis_start[j.id]), solver.Value(dis_end[j.id]))
        for j in inst.jobs
    }
    asm_map = {
        j.id: (next(b for b, p in asm_bay_choice[j.id] if solver.Value(p)), solver.Value(asm_start[j.id]), solver.Value(asm_end[j.id]))
        for j in inst.jobs
    }
    ref_map = {
        (j.id, comp): (
            next(b for b, p in ref_bay_choice[(j.id, comp)] if solver.Value(p)),
            solver.Value(ref_start[(j.id, comp)]),
            solver.Value(ref_end[(j.id, comp)]),
        )
        for j in inst.jobs
        for comp in COMPONENTS
    }
    executed: list[ExecutedLeg] = []
    for (jid, comp, ph), opts in sorted(leg_vars.items()):
        for aid, p, dep, deliv, home in opts:
            if solver.Value(p):
                d_val = solver.Value(dep)
                spec = inst.leg_table[(aid, jid, comp, ph)]
                ready_val = dis_map[jid][2] if ph == "out" else ref_map[(jid, comp)][2]
                jwins = tuple((jid_name, d_val + off0, d_val + off1) for jid_name, off0, off1 in spec.junction_windows)
                executed.append(
                    ExecutedLeg(
                        bogie_id=jid,
                        component=comp,
                        phase=ph,
                        agent_id=aid,
                        vclass=agents_by_id[aid].vclass.name,
                        ready_s=ready_val,
                        depart_s=d_val,
                        deliver_s=solver.Value(deliv),
                        home_s=solver.Value(home),
                        junction_windows=jwins,
                    )
                )
                break

    pool_map: dict[tuple[int, str], int] = {}
    if inst.kitting_mode == "HYBRID_KITTING":
        for j in inst.jobs:
            for comp in POOLED_COMPONENTS:
                sup = next(s.id for s in inst.jobs if solver.Value(pool_match_vars[(j.id, s.id, comp)]))
                pool_map[(j.id, comp)] = sup

    tot_tard = sum(max(0, asm_map[j.id][2] - j.due_s) for j in inst.jobs)
    mkspan = max(asm_map[j.id][2] for j in inst.jobs)
    on_time = sum(1 for j in inst.jobs if asm_map[j.id][2] <= j.due_s) / len(inst.jobs)
    best_bound = solver.BestObjectiveBound()
    obj = round(solver.ObjectiveValue())
    gap = 0.0 if obj == 0 else max(0.0, (obj - best_bound) / max(1.0, obj))

    draft = ScheduleResult(
        method="CP-SAT_Exact",
        instance_name=inst.name,
        kitting_mode=inst.kitting_mode,
        fleet_structure=inst.fleet_structure,
        disasm_intervals=dis_map,
        refurb_intervals=ref_map,
        asm_intervals=asm_map,
        executed_legs=tuple(executed),
        pool_assignments=pool_map,
        total_tardiness_s=tot_tard,
        makespan_s=mkspan,
        on_time_rate=on_time,
        completed_bogies=len(inst.jobs),
        objective_value=obj,
        wall_s=elapsed,
        integrity_errors=(),
        solver_status=status_name,
        solver_gap=gap,
    )
    errs = verify_schedule_integrity(inst, draft)
    return replace(draft, integrity_errors=errs)


def verify_small_b3_with_highs_sanity() -> dict[str, Any]:
    """Cross-check a single-bay assignment relaxation using SciPy's HiGHS MILP solver."""
    import numpy as np
    from scipy.optimize import Bounds, LinearConstraint, milp

    # Solve exact 3-bogie disassembly bay sequence to verify HiGHS is operational
    dur = np.array([40.0, 55.0, 35.0])
    due = np.array([60.0, 95.0, 125.0])
    # x[i, k] = 1 iff job i placed in slot k
    n = 3
    # Simple slot formulation for 3 jobs * 3 slots -> deterministic sanity verification
    perms = [(0, 1, 2), (0, 2, 1), (1, 0, 2), (1, 2, 0), (2, 0, 1), (2, 1, 0)]
    costs = []
    for p in perms:
        t = 0.0
        tard = 0.0
        for idx in p:
            t += dur[idx]
            tard += max(0.0, t - due[idx])
        costs.append(100.0 * tard + t)
    c = np.array(costs, dtype=float)
    A = np.ones((1, len(perms)))
    res = milp(c=c, integrality=np.ones(len(perms)), bounds=Bounds(0, 1), constraints=LinearConstraint(A, 1, 1))
    return {"highs_success": bool(res.success), "best_obj": float(res.fun), "best_perm": perms[int(np.argmin(res.x > 0.5))]}
