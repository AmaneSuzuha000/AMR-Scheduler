"""Optimistic DAG critical paths and a time-indexed capacity relaxation for RF-MARS.

Durations come from the configured plant, not observed queue or reservation wait.
Fractional wagon completion, preemptible work inside each feasible operation window,
and class splitting on transport legs can only enlarge the feasible set.
"""
from collections import Counter
from dataclasses import dataclass
from math import floor, isfinite

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import coo_matrix

from amr_sched.rf_mars.hetero_fleet import PAYLOAD_UNITS
from amr_sched.rf_mars.kitting_dag import TURNAROUND_TARGET_S
from amr_sched.unified_runtime.integrated_model import PROFILES, rework_seconds
from tools.wheelset_scene.whole_line_runtime import FULL_STAGES


@dataclass(frozen=True)
class Operation:
    name: str
    predecessors: tuple[str, ...]
    # Alternative resources with resource-specific minimum work in seconds.
    choices: tuple[tuple[str, float], ...]
    critical_s: float


def build_dag(session, wagon, *, expected=False):
    e = session._engine
    wid = wagon.spec.id
    profile = PROFILES[e._repair_classes[wid]]
    ops = {}

    def add(name, predecessors, choices, critical_s=None):
        ops[name] = Operation(name, tuple(predecessors), tuple(choices),
                              min((v for _, v in choices), default=float('inf')) if critical_s is None else critical_s)

    def duration(stage):
        work = e._duration(wagon, stage)
        branch = 'bogie' if stage.startswith('bogie_') else stage
        if expected and branch == 'bogie':
            fraction = {'bogie_disassemble': .3, 'bogie_core': .3, 'bogie_reassemble': .4}.get(stage, 1.)
            delta = (profile.bogie_rework - e.has_class_rework(wid, 'bogie')) * rework_seconds('bogie', False, True)
            work += delta * e.machine_work_scale * fraction
        return work

    def bay(stage, predecessors):
        loc = e._wagon_facility(stage, wagon)
        add(stage, predecessors, ((f'bay:{stage}:{loc}', duration(stage)),))

    # A chained assignment starts at the preceding dropoff, otherwise at home.
    # Include every dock (also the ASRS dock) and background dropoff, regardless
    # of whether that predecessor could actually occur. Zero is legal when a
    # pickup coincides with such a dropoff. Never charge a mandatory return home.
    possible_dropoffs = {n for nodes in e.topology.facilities.values() for n in nodes} | {e._asrs_dock()}
    # Background legs use the same facility nodes.
    homes = {}
    for a in e.agents:
        homes.setdefault(a.vehicle, set()).add(a.home)
    empty_s = {}

    def leg(component, phase, source, target, predecessors):
        a, b = e._wagon_facility(source, wagon), e._wagon_facility(target, wagon)
        choices, loaded = [], []
        for vehicle, berths in homes.items():
            if not vehicle.permits(component, PAYLOAD_UNITS[component]):
                continue
            travel = e.router.distance(vehicle, a, b)
            if travel is None:
                continue
            # All modeled production pickups are themselves a possible dropoff,
            # so the provable unconditional empty lower bound is often zero.
            deadhead = 0 if a in possible_dropoffs else min(
                (d for h in berths | possible_dropoffs if (d := e.router.distance(vehicle, h, a)) is not None),
                default=0)
            choices.append((f'agv:{vehicle.name}', travel + deadhead))
            loaded.append(travel)
            empty_s[component, phase, vehicle.name] = deadhead
        name = f'{component}.{phase}'
        add(name, predecessors, choices, min(loaded, default=float('inf')))
        return name

    def wheelset(predecessor):
        for stage in FULL_STAGES:
            name = stage['id']
            work = e.wheelset_device_time(wid, session._wheelset_device_work(name), magnetic=name == 'magnetic')
            if expected and name == 'magnetic':
                work += (profile.wheelset_rework - e.has_class_rework(wid, 'wheelset')) * rework_seconds(
                    'wheelset', False, True) * e.machine_work_scale
            op = f'wheelset:{name}'
            add(op, (predecessor,), ((op, work),))
            predecessor = op
        return predecessor

    bay('disassembly', ())
    joins = []
    nested = e.process_topology_mode == 'nested_blocks'
    for component in ('coupler', 'brake_valve', 'bogie') if nested else ('coupler', 'brake_valve', 'wheelset', 'bogie'):
        out = leg(component, 'outbound', 'disassembly', component, ('disassembly',))
        if component == 'bogie' and nested:
            bay('bogie_disassemble', (out,))
            bay('bogie_core', ('bogie_disassemble',))
            ws_out = leg('wheelset', 'nested_outbound', 'bogie', 'wheelset', ('bogie_disassemble',))
            ws_return = leg('wheelset', 'nested_return', 'wheelset', 'bogie', (wheelset(ws_out),))
            bay('bogie_reassemble', ('bogie_core', ws_return))
            ready = 'bogie_reassemble'
        elif component == 'wheelset':
            ready = wheelset(out)
        else:
            bay(component, (out,))
            ready = component
        joins.append(leg(component, 'return', component, 'assembly', (ready,)))
    bay('assembly', joins)
    return ops, empty_s


def path_windows(ops):
    """CP and offsets from release / deadline without resource contention."""
    earliest, tail = {}, dict.fromkeys(ops, 0.)
    for op in ops.values():
        earliest[op.name] = max((earliest[p] + ops[p].critical_s for p in op.predecessors), default=0.)
    for op in reversed(tuple(ops.values())):
        for p in op.predecessors:
            tail[p] = max(tail[p], tail[op.name] + op.critical_s)
    return earliest['assembly'] + ops['assembly'].critical_s, earliest, tail


def capacity_bound(cohort, capacities, horizon, calendar, *, deadline_window=None, bin_s=1800):
    """Maximise fractional completions with work allocated into 30-minute bins.

    Capacity is shared over all eligible windows. Per-leg fractions are implicit:
    sum(work allocated / seconds for selected class) must equal wagon fraction.
    Exceptions (off-shift and partial-bin eligibility) relax these constraints,
    never round actual work or deadlines inward.
    """
    objective, rhs, ub_rhs = [-1.] * len(cohort), [], []
    eq_r, eq_c, eq_v, ub_r, ub_c, ub_v = [], [], [], [], [], []
    rows, bounds = {}, [(0., 0.)] * len(cohort)
    for index, (arrival, ops) in enumerate(cohort):
        cp, early, tail = path_windows(ops)
        due = min(horizon, arrival + deadline_window) if deadline_window else horizon
        eligible = cp <= due - arrival + 1e-7
        bounds[index] = (0., float(eligible))
        if not eligible:
            continue
        for name, op in ops.items():
            if op.critical_s == 0:
                continue
            eq = len(rhs)
            rhs.append(0.)
            eq_r.append(eq); eq_c.append(index); eq_v.append(-1.)
            start, end = arrival + early[name], due - tail[name]
            for resource, work in op.choices:
                for slot in range(int(start // bin_s), int(np.ceil(end / bin_s))):
                    left, right = slot * bin_s, min(horizon, (slot + 1) * bin_s)
                    overlap = max(0., min(right, end) - max(left, start))
                    if overlap <= 1e-8:
                        continue
                    key = resource, slot
                    if key not in rows:
                        rows[key] = len(ub_rhs)
                        available = calendar.overlap(left, right) if resource.startswith('bay:') else right - left
                        ub_rhs.append(available * capacities[resource])
                    col = len(objective)
                    objective.append(0.)
                    bounds.append((0., min(1., overlap / work)))
                    eq_r.append(eq); eq_c.append(col); eq_v.append(1.)
                    ub_r.append(rows[key]); ub_c.append(col); ub_v.append(work)
    if not any(b[1] for b in bounds[:len(cohort)]):
        return dict(fractional_upper=0.0, U=0, lp_variables=len(objective), positive_shadow_price_resources={})
    eq = coo_matrix((eq_v, (eq_r, eq_c)), shape=(len(rhs), len(objective))).tocsc()
    ub = coo_matrix((ub_v, (ub_r, ub_c)), shape=(len(ub_rhs), len(objective))).tocsc()
    lp = linprog(objective, A_eq=eq, b_eq=rhs, A_ub=ub, b_ub=ub_rhs, bounds=bounds, method='highs')
    if not lp.success:
        raise RuntimeError(lp.message)
    # Add a small numerical tolerance before flooring the continuous bound.
    shadow = Counter(resource for (resource, _), row in rows.items() if lp.ineqlin.marginals[row] < -1e-9)
    return dict(fractional_upper=-float(lp.fun), U=min(len(cohort), floor(-lp.fun + 1e-6)),
                lp_variables=len(objective), positive_shadow_price_resources=dict(shadow))


def bounds_for_session(session, horizon):
    e = session._engine
    capacities = Counter(f'agv:{a.vehicle.name}' for a in e.agents)
    for stage in ('disassembly', 'assembly', 'bogie', 'bogie_disassemble', 'bogie_core',
                  'bogie_reassemble', 'coupler', 'brake_valve'):
        for loc in e.topology.facilities[e._bogie_bay_aliases.get(stage, stage)]:
            capacities[f'bay:{stage}:{loc}'] = e._bay_capacities.get(stage, 1)
    for place in session._whole_line.runtime.places:
        if place.id != 'infeed':
            capacities[f'wheelset:{place.id}'] = place.capacity
    cohort, rows = [], []
    for wid, arrival in sorted(e._exogenous_arrivals.items()):
        if arrival > horizon:
            continue
        wagon = e.wagons[wid]
        ops, empty = build_dag(session, wagon)
        cp, _, _ = path_windows(ops)
        expected, _, _ = path_windows(build_dag(session, wagon, expected=True)[0])
        cohort.append((arrival, ops))
        rows.append(dict(wagon_id=wid, arrival_s=arrival, cp_s=cp if isfinite(cp) else None,
                         expected_work_proxy_cp_s=expected if isfinite(expected) else None,
                         infeasible_3h=cp > TURNAROUND_TARGET_S, minimum_empty_leg_s=min(empty.values(), default=0),
                         maximum_of_minimum_empty_leg_s=max(empty.values(), default=0)))
    return dict(wagons=rows, capacities=dict(capacities),
                shift=capacity_bound(cohort, capacities, horizon, e.shift_calendar),
                arrival_3h=capacity_bound(cohort, capacities, horizon, e.shift_calendar,
                                           deadline_window=TURNAROUND_TARGET_S))
