"""Stress fixed-G3 planning, physical shielding and DETA fairness under high concurrency."""
from argparse import ArgumentParser
from collections import Counter
from dataclasses import replace
from functools import partial
from itertools import product
from math import atan2, ceil, cos, sin
from pathlib import Path
from shutil import rmtree
from time import perf_counter

from amr_sched.unified_runtime.pdg_bridge import build_wait_graph
from amr_sched.unified_runtime.spatiotemporal_planner import T0, T2, T3, T4, T4_BATCHED
from .mission_b_runtime import (
    HERE, RUN_ID, SAFETY, cell_means, common_metrics, digest, dump, paired_hashes, production, run_cases, safe, source_hashes,
)
from .saturated_traffic_benchmark import CYCLIC, SEEDS, TREE, SaturatedEngine, metrics

STRESS_ARMS = (T0, T2, T3, T4)
PACKED, FAULTS, FAIRNESS = 'S_PackedBerths', 'S_DockOverrunAndFaults', 'S_FairnessAging'
NOMINAL, PERTURBED = 'S_PhysicalCBF_Nominal', 'S_PhysicalCBF_Perturbed'


class StressEngine(SaturatedEngine):
    def __init__(self, seed, mode, scenario, cell, horizon):
        self.cell = cell
        self.offering = True
        self.fault_trace = []
        self.bypasses = Counter()
        self.observed_scc = set()
        self._aging_targets = set()
        super().__init__(seed, 100, horizon, mode, scenario=scenario)

    def _approved_dock_s(self, agent, job, *, record=False):
        return (2 if self.cell == FAULTS else 1) * super()._approved_dock_s(agent, job, record=record)

    def _offer(self, od):
        if self.offering:
            super()._offer(od)
            if self.cell == FAIRNESS and od[0] == 'bogie':
                job = self.jobs[-1]
                job.due_s = int(self.now) + 10800
                self._aging_targets.add(job.id)

    def _dispatch(self):
        if not self.offering:
            self.dirty = False
            return
        if self.cell != FAIRNESS:
            super()._dispatch()
            if self.cell == FAULTS:
                components = build_wait_graph(self).components()
                self.observed_scc.update(tuple(component) for component in components)
                self._pdg.review(self)
            return
        self.dirty = False
        fleet = [self.agents[i] for i in sorted(self.idle - self._fleet_unavailable)]
        if not fleet or not self.pending:
            return
        policy = self._dispatch_policy
        jobs = sorted(self.pending.values(), key=lambda job: (job.released_s, job.due_s, job.id))
        estimates = {}
        costs = {(a.id, j.id): round(cost) for a in fleet for j in jobs
                 if (cost := self._cost(a, j, estimates)) is not None}
        head = jobs[0]
        blocked = set()
        compatible = [a for a in fleet if (a.id, head.id) in costs]
        if compatible:
            best = min(compatible, key=lambda a: (costs[a.id, head.id], a.id))
            depart, _, _ = self._plan_contiguous(self._route(best, head), self.now, str(head.id),
                                                 start_node=best.home, footprint=best.vehicle.footprint)
            if depart > self.now + policy.escrow_window_s:
                blocked.add(head.id)
        requests = policy.propose(self.now, jobs, fleet, costs, blocked_jobs=blocked, deferrals=self._job_deferrals)
        if self.traffic_planner_mode == T4_BATCHED:
            requests = self._direction_batches(requests, lambda req: self.pending[req.job_id],
                lambda req: self._loaded_direction(self.agents[req.carrier_id], self.pending[req.job_id]))
        self._prune_calendar()
        for req in requests:
            job = self.pending[req.job_id]
            if self._assign(self.agents[req.carrier_id], job) is not False:
                if (head.id in self.pending and head.id in self._aging_targets and self.now-head.released_s >= policy.waiting_s
                        and (req.carrier_id, head.id) in costs and job.released_s >= head.released_s):
                    self.bypasses[head.id] += 1
                self._offer(self.od_by_job[job.id])
        if blocked and self.now + 30 <= self.config.horizon_s:
            retry = ceil(self.now) + 30
            if retry not in self._escrow_retry_at:
                self._escrow_retry_at.add(retry)
                self._at(retry, self._retry_escrow_dispatch)
        self.dirty = False

    def close_booked_lane(self):
        options = [(sum(a > self.now for a, *_ in rows), res) for book in
                   (self.calendar.bookings, self.calendar.follow_bookings) for res, rows in book.items()
                   if res.startswith('lane:') and 'parking' not in res]
        count, lane = max(options, default=(0, None))
        self.fault_trace.append(dict(self.inject_fault('lane_closure', target=lane, duration_s=420),
                                     future_leases_at_injection=count, injected_s=self.now))


def saturated_stress(case):
    start = perf_counter()
    cell, scenario, seed, arm = (case[k] for k in ('stress', 'scenario', 'seed', 'arm'))
    horizon = case.get('horizon_s', 7200)
    e = StressEngine(seed, arm, scenario, cell, horizon)
    if cell == FAULTS:
        e._at(90, e.close_booked_lane)
        e._at(180, partial(e.inject_fault, 'bay_outage', duration_s=420))
        e.schedule_fleet_outage(220, 660, tuple(range(0, 100, 10)))
    e._settle()
    e._advance_to(horizon)
    row = common_metrics(metrics(e), e)
    offered, done = len(e.jobs), row['completed_transports']
    active = sum(a.job is not None and a.job.delivered_s is None for a in e.agents)
    eligible = tuple(e._aging_targets)
    aged = [e.jobs[jid] for jid in eligible if horizon - e.jobs[jid].released_s >= e._dispatch_policy.waiting_s]
    # This is the DETA contract on the head deferral count. Job-level compatible
    # overtakes are counted separately and may include a batch of assignments.
    audit = e._dispatch_policy.audit_summary(e.now, e.pending.values())
    bound = audit['max_head_deferrals_bound']
    max_bypass = max(e.bypasses.values(), default=0)
    e.offering = False
    committed = {a.job.id for a in e.agents if a.job is not None}
    finish_bound = max((end for book in (e.calendar.bookings, e.calendar.follow_bookings)
                        for rows in book.values() for _, end, *_ in rows), default=horizon)
    e.config = replace(e.config, horizon_s=max(horizon, finish_bound))
    e._advance_to(e.config.horizon_s)
    demand = digest([seed, scenario, horizon, e.od, e.od_depth])
    row.update(cell=case['cell'], scenario=scenario, stress=cell, seed=seed, arm=arm, mode=arm, fleet=100,
               horizon_s=horizon, demand_sha256=demand, cohort_sha256=demand,
               shock_trace_sha256=digest([cell, scenario, seed]), strict_conservation_ok=offered == len(e.pending) + active + done,
               stranded_tours=len(committed - e.tour_returns.keys()), collisions=e.collisions,
               deadlocks=len(e.monitor.deadlocks), livelocks=e.monitor.livelock_episodes,
               headway_violations=e.headway_violations, pdg_exit_free_components=[list(c) for c in sorted(e.observed_scc)],
               max_bypass_count=max_bypass, fairness=dict(heavy_offered=len(eligible), heavy_aged=len(aged),
                   heavy_assigned=sum(j.assigned_s is not None for j in aged), escrow_grants=audit['escrow_grants'],
                   head_deferral_limit=bound, head_deferrals_observed=audit['max_head_deferral_observed'],
                   bound_satisfied=audit['max_head_deferral_observed'] <= bound),
               berth_slots=sum(e.topology.nodes[node].capacity.slots for node in e.topology.staging),
               dock_duration_multiplier=2 if cell == FAULTS else 1, fault_trace=e.fault_trace,
               fault_events=[list(event) for event in e.event_log if event[1].startswith(('fault_', 'fleet_', 'bay_restored'))],
               wall_s=perf_counter() - start)
    return row


def _run_physical_cbf_case(case):
    """Run P4 physical CBF panel; perturbed runs inject paired speed-intervention and safe-stop hazards."""
    from experiments.v260_integrated_prod_logistics.regimes import build_workload
    from .mission_b_runtime import REGIMES, make_production, common_metrics, ARMS, digest
    from dataclasses import asdict

    if case['stress'] != PERTURBED:
        row = production(case)
        row.update(stress=case['stress'], scenario=TREE, physical_feedback=True,
                   f2_disturbance_profile=case['settings']['f2_disturbance_profile'])
        return row

    start = perf_counter()
    seed, cell, arm = (case[k] for k in ('seed', 'cell', 'arm'))
    regime = REGIMES[case['regime']]
    workload = build_workload(seed, regime)
    horizon = case.get('horizon_s', regime.shift_hours * 3600)
    if 'horizon_s' in case:
        from amr_sched.rf_mars.kitting_dag import Workload
        workload = Workload(tuple(w for w in workload.wagons if w.release_s < horizon), workload.background)
    settings = dict(case.get('settings', {}))
    session = make_production(case, regime, workload, settings, horizon)
    engine = session._engine
    orig_begin = engine._begin_step
    injected = {'speed': False, 'stop': False}
    hazard_trace = []

    def _inject_paired_hazards(agent, step):
        if step.seconds and step.resource.startswith('lane:') and not step.resource.startswith('lane:rf-mars-parking'):
            src_id = agent.resource.removeprefix('node:')
            tgt_id = engine._arc_endpoints.get((step.resource, src_id))
            if src_id in engine.topology.nodes and tgt_id in engine.topology.nodes:
                src_n, tgt_n = engine.topology.nodes[src_id], engine.topology.nodes[tgt_id]
                yaw = atan2(tgt_n.y - src_n.y, tgt_n.x - src_n.x)
                if not injected['speed'] and engine.now >= 120:
                    hx = src_n.x + 1.55 * cos(yaw) - 0.60 * sin(yaw)
                    hy = src_n.y + 1.55 * sin(yaw) + 0.60 * cos(yaw)
                    h = engine.inject_physical_hazard(hx, hy, start_s=engine.now, duration_s=3.0)
                    hazard_trace.append(dict(kind='speed_reduction', **h))
                    injected['speed'] = True
                elif injected['speed'] and not injected['stop'] and engine.now >= 480:
                    hx = src_n.x + 1.30 * cos(yaw)
                    hy = src_n.y + 1.30 * sin(yaw)
                    h = engine.inject_physical_hazard(hx, hy, start_s=engine.now, duration_s=4.0)
                    hazard_trace.append(dict(kind='safe_stop', **h))
                    injected['stop'] = True
        return orig_begin(agent, step)

    engine._begin_step = _inject_paired_hazards
    frame = session.run(horizon)
    cohort = [dict(id=w.id, arrival_s=w.release_s, due_s=engine._wagon_due(engine.wagons[w.id]),
                   repair_class=engine._repair_classes[w.id].value) for w in workload.wagons]
    outcomes = [dict(id=w.spec.id, disassembly_start_s=w.disassembly_start_s, completion_s=w.completed_s)
                for w in engine.wagons.values()]
    demand = [asdict(w) for w in workload.wagons]
    kpi = engine.research_kpis()
    row = common_metrics(metrics(engine), engine)
    finished = sum(w['completion_s'] is not None for w in outcomes)
    trace = dict(kind='physical_perturbed_hazard', hazards=['speed_reduction', 'safe_stop'])
    rf = frame.state['rf_mars']
    row.update(cell=cell, seed=seed, arm=arm, mode=ARMS[arm], regime=regime.id, fleet=regime.agvs,
               horizon_s=horizon, followup_s=0, demand_sha256=digest(demand), cohort_sha256=digest(cohort),
               shock_trace_sha256=digest(trace), shock_trace=trace, hazard_trace=hazard_trace,
               cohort=cohort, outcomes=outcomes, wagon_completions=finished,
               completion_ratio=finished / len(cohort), offered_wagons=len(cohort),
               deadhead_per_completed_wagon_s=row['deadhead_s'] / finished if finished else None,
               max_head_deferral_observed=engine._dispatch_policy.audit_summary().get('max_head_deferral_observed')
               if hasattr(engine._dispatch_policy, 'audit_summary') else None,
               max_bypass_count=None,
               stranded_tours=sum(a.job is not None and not any(event[3] and event[3][0] is a for event in engine.events)
                                  for a in engine.agents),
               collisions=max(engine.collisions, rf['safety']['conflicting_occupancy']),
               deadlocks=len(engine.monitor.deadlocks), livelocks=engine.monitor.livelock_episodes,
               headway_violations=engine.headway_violations,
               strict_conservation_ok=frame.state['mes_wms']['summary']['conservation_ok'],
               completed_wagon_bom_coverage=frame.state['subline_kitting']['completed_wagon_bom_coverage_ratio'],
               wms_stockout_holds=len(session.mes_wms._stockout_holds),
               stress=case['stress'], scenario=TREE, physical_feedback=True,
               f2_disturbance_profile='perturbed', wall_s=perf_counter() - start,
               **{key: kpi[key] for key in ('within_3h_from_disassembly_ratio', 'within_3h_from_arrival_ratio',
                                           'restricted_turnaround_from_arrival_s', 'mean_turnaround_from_disassembly_s')})
    row['infeasible_blocks'] += rf['traffic_audit']['clearance_audit']['stalled_route_count']
    return row


def worker(case):
    if case['stress'] in (NOMINAL, PERTURBED):
        return _run_physical_cbf_case(case)
    return saturated_stress(case)


def cases(seeds, smoke=False):
    rows = [dict(cell=f'{stress}_{scenario}', stress=stress, scenario=scenario, seed=seed, arm=arm)
            for stress, scenario, seed, arm in product((PACKED, FAULTS, FAIRNESS), (TREE, CYCLIC), seeds,
                                                      (*STRESS_ARMS, T4_BATCHED))
            if (arm in (T3, T4, T4_BATCHED) if stress == FAIRNESS else arm in STRESS_ARMS)]
    rows.extend(dict(cell=f'{stress}_{regime}', stress=stress, regime=regime, seed=seed, arm=arm,
                     settings=dict(physical_feedback=True,
                                   f2_disturbance_profile='nominal' if stress == NOMINAL else 'perturbed'))
                for stress, regime, seed, arm in product((NOMINAL, PERTURBED), ('R2_Cal', 'R3_Cal'), seeds, STRESS_ARMS))
    if smoke:
        rows = [dict(row, horizon_s=2400 if row['stress'] in (NOMINAL, PERTURBED) else 900)
                for row in rows if row['arm'] in (T0, T4_BATCHED) or
                (row['arm'] == T3 and row['stress'] == FAIRNESS)]
    return rows


def finalize(rows, seeds):
    failures = [dict(cell=r['cell'], arm=r['arm'], seed=r['seed']) for r in rows if not safe(r)
                or bool(r.get('pdg_exit_free_components'))
                or (r['stress'] == FAULTS and r['fault_trace'][0]['future_leases_at_injection'] == 0)
                or (r['stress'] == FAIRNESS and not r['fairness']['bound_satisfied'])
                or (r['stress'] in (NOMINAL, PERTURBED) and (not r.get('cbf_native_shield_attached') or not r.get('cbf_native_calls')))
                or (r['stress'] == PERTURBED and (not r.get('cbf_speed_interventions') or not r.get('cbf_safe_stops')))]
    phys_rows = [r for r in rows if r['stress'] in (NOMINAL, PERTURBED)]
    pert_rows = [r for r in rows if r['stress'] == PERTURBED]
    nonphys_rows = [r for r in rows if r['stress'] not in (NOMINAL, PERTURBED)]
    clearances = [r['cbf_min_clearance_m'] for r in phys_rows if r.get('cbf_min_clearance_m') is not None]
    cbf_summary = dict(
        physical_runs=len(phys_rows),
        nonphysical_saturated_runs=len(nonphys_rows),
        physical_shield_attached_runs=sum(bool(r.get('cbf_native_shield_attached')) for r in phys_rows),
        nonphysical_shield_attached_runs=sum(bool(r.get('cbf_native_shield_attached')) for r in nonphys_rows),
        total_native_calls=sum(int(r.get('cbf_native_calls', 0)) for r in phys_rows),
        total_native_interventions=sum(int(r.get('cbf_interventions', 0)) for r in phys_rows),
        total_speed_interventions=sum(int(r.get('cbf_speed_interventions', 0)) for r in pert_rows),
        total_safe_stops=sum(int(r.get('cbf_safe_stops', 0)) for r in pert_rows),
        total_native_infeasible_blocks=sum(int(r.get('cbf_infeasible_blocks', 0)) for r in pert_rows),
        min_clearance_m=min(clearances) if clearances else None,
        perturbed_end_to_end_verified=all(
            r.get('cbf_speed_interventions', 0) >= 1 and r.get('cbf_safe_stops', 0) >= 1 for r in pert_rows
        ) if pert_rows else False,
    )
    return dict(run_id=RUN_ID, workers=16, seeds=list(seeds), runs=rows, cell_means=cell_means(rows),
                paired_hashes=paired_hashes(rows), failures=failures, cbf_shield_summary=cbf_summary,
                max_violations={key: max(r[key] for r in rows) for key in SAFETY})


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--smoke', action='store_true')
    parser.add_argument('--out-dir', type=Path, default=HERE)
    args = parser.parse_args()
    seeds = SEEDS[:1] if args.smoke else SEEDS
    checkpoint = args.out_dir / '.p4_checkpoints'
    rows = run_cases(worker, cases(seeds, args.smoke), checkpoint, digest(source_hashes()))
    data = finalize(rows, seeds)
    dump(args.out_dir / 'p4_liveness_safety_stress.json', data)
    rmtree(checkpoint)
    print(f'P4 {len(rows)} runs, {len(data["failures"])} stress gate failures', flush=True)


if __name__ == '__main__':
    main()
