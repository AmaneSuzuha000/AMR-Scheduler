"""Demand-saturated cross-shop RF-MARS transport on registered shop graphs."""
from collections import Counter
from math import ceil, isclose
from random import Random
from statistics import mean

from amr_sched.rf_mars.hetero_fleet import PAYLOAD_UNITS
from amr_sched.rf_mars.kitting_dag import Workload
from amr_sched.rf_mars.schema import BRANCHES
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine
from amr_sched.unified_runtime.scenario_loader import load_scenario
from amr_sched.unified_runtime.spatiotemporal_planner import PRICED_DISPATCH, T0, T1A, T1B, T4_BATCHED

SEEDS = tuple(range(10021, 10026))
TREE, CYCLIC = 'railway03_slp', 'railway01'
CHURN = ('distinct_spatial_reroutes', 'retiming_changes', 'berth_changes')
DECISIONS = ('routing_price_flips', 'dispatch_pair_flips', 'positive_actual_departure_toll_commits',
             'positive_first_step_toll_commits', 'direction_batch_reordered_positions')
AGV_MODES = ('moving_loaded_s', 'moving_deadhead_s', 'docking_loading_s', 'waiting_reservation_s', 'idle_s')


def percentile(values, p):
    return sorted(values)[max(0, ceil(p * len(values)) - 1)] if values else None


def eligibility(engine):
    if engine.traffic_planner_mode == T1A and not engine._traffic_has_cycles:
        return 'graph_ineligible_tree'
    slots = sum(engine.topology.nodes[berth].capacity.slots for berth in engine.topology.staging)
    fleet = len(engine.agents)
    if engine.traffic_planner_mode == T1B and slots == fleet:
        return f'berth_saturated_{fleet}_of_{slots}'
    return 'eligible'


def metrics(e):
    a = e.event_time_accounting()
    done = [j for j in e.jobs if j.delivered_s is not None]
    turn = [j.delivered_s - j.released_s for j in done]
    moving = a['moving_loaded_s'] + a['moving_deadhead_s']
    busy = a['fleet_seconds'] - a['idle_s']
    t = e._traffic_counts
    sipp = e._traffic_treatment.sipp if e._traffic_treatment else None
    lat = [v / 1e6 for v in e._traffic_latency_ns]
    max_wait = max((e.now - job.released_s for job in e.pending.values()
                    if any(ag.vehicle.permits(job.component, job.payload) for ag in e.agents)), default=0)
    return dict(eligibility=eligibility(e), completed_transports=len(done), jobs_per_hour=3600 * len(done) / e.now,
                transport_latency_mean_s=mean(turn) if turn else None, transport_latency_p95_s=percentile(turn, .95),
                peak_traveling=a['peak_traveling_agvs'], mean_traveling=moving / e.now,
                peak_busy=a['peak_busy_agvs'], mean_busy=busy / e.now,
                reservation_wait_s=a['waiting_reservation_s'], reservation_wait_share=a['waiting_reservation_s'] / busy if busy else 0.,
                deadhead_s=a['moving_deadhead_s'], deadhead_per_completed_transport_s=(a['moving_deadhead_s'] / len(done) if done else None),
                eligible_job_max_wait_s=max(max_wait, e.max_dispatch_wait), collisions=e.collisions,
                deadlocks=len(e.monitor.deadlocks), headway_violations=e.headway_violations,
                infeasible_blocks=e.capability_violations + max(
                    0, getattr(e._headway, '_audit', {}).get('native_infeasible_blocks', 0) - getattr(e, '_cbf_safe_stops', 0),
                ),
                g3_verifier_rejections=t['g3_verifier_rejections'], stale_epoch_rejections=t['stale_epoch_rejections'],
                planner_p50_ms=percentile(lat, .50), planner_p99_ms=percentile(lat, .99), planner_samples=len(lat),
                **{key: t[key] for key in (*CHURN, *DECISIONS)},
                search_funnel=e._traffic_search_funnel,
                opposing_corridor_wait_shift_s=sum(row['seconds'] for row in a['selected_plan_incremental_shift_s']
                                                   if row['reason'] == 'opposing_corridor'),
                verified_commits=t['verified_commits'], chained_dispatches=e._chained_dispatches,
                traffic_counters=dict(t), sipp_counters=dict(sipp.telemetry) if sipp else {},
                meso_diagnostics=e._meso.diagnostics if e._meso else None,
                event_time_balance_ok=isclose(sum(a[k] for k in AGV_MODES), a['fleet_seconds'], rel_tol=0, abs_tol=1e-6),
                event_time={k: a[k] for k in (*AGV_MODES, 'fleet_seconds')})


class SaturatedEngine(RFMarsEngine):
    def __init__(self, seed, n, horizon, mode, *, native=True, scenario=TREE):
        self.spec = load_scenario(scenario)
        super().__init__(self.spec, Workload(()), RunConfig(seed=seed, fleet_size=n, horizon_s=horizon),
                         traffic_planner_mode=mode, traffic_audit=True, traffic_native=native,
                         fleet_model='non_nested_5class', parking_design_fleet_size=100,
                         preserve_legacy_t0_timing=False)
        self.od = []
        for component in BRANCHES:
            for a, b in (('disassembly', component), (component, 'assembly')):
                for source in self.topology.facilities[a]:
                    for target in self.topology.facilities[b]:
                        if source != target and any(c.vehicle.permits(component, PAYLOAD_UNITS[component])
                            and self.router.path(c.vehicle, source, target) is not None for c in self.agents):
                            self.od.append((component, source, target))
        Random(seed).shuffle(self.od)
        self.od_by_job = {}
        self.od_depth = max(2, ceil(n / len(self.od)))
        for _ in range(self.od_depth):
            for od in self.od:
                self._offer(od)

    def _offer(self, od):
        self._create_job(*od, 'saturated')
        self.od_by_job[self.jobs[-1].id] = od

    def _dispatch(self):
        self.dirty = False
        available = sorted(self.idle - self._fleet_unavailable)
        if not available or not self.pending:
            return
        self.dispatch_events += 1
        self._prune_calendar()
        remaining = set(available)
        estimates, penalties = {}, {}
        # All arms replenish the assigned OD immediately. Batching reorders
        # fresh offers within the window defined by DETA's deferral bound.
        jobs = sorted(self.pending.values(), key=lambda j: (j.released_s, j.id))
        if self.traffic_planner_mode == T4_BATCHED:
            def direction(job):
                agent = next((self.agents[aid] for aid in available
                              if self.agents[aid].vehicle.permits(job.component, job.payload)), None)
                return self._loaded_direction(agent, job) if agent else None
            jobs = self._direction_batches(jobs, lambda job: job, direction)
        for job in jobs:
            if not remaining:
                break
            choices, unpriced = [], []
            priced = self.traffic_planner_mode in PRICED_DISPATCH
            if priced:
                self._meso.update(self.calendar, self.now)
            for aid in sorted(remaining):
                a = self.agents[aid]
                cost = self._cost(a, job, estimates)
                if cost is None:
                    continue
                unpriced.append((cost, aid))
                toll = self._dispatch_slot_toll(a, job, penalties) if priced else 0.
                choices.append((cost + toll, aid))
            if choices:
                _, aid = min(choices)
                if self._assign(self.agents[aid], job) is not False:
                    self._traffic_counts['dispatch_pair_flips'] += int(priced and aid != min(unpriced)[1])
                    remaining.remove(aid)
                    self._offer(self.od_by_job[job.id])
        self.dirty = False


def run_saturated(seed, n, mode=T0, horizon_s=7200, *, native=True, configure=None, scenario=TREE):
    engine = SaturatedEngine(seed, n, horizon_s, mode, native=native, scenario=scenario)
    if configure:
        configure(engine)
    engine._settle()  # Release the initial backlog at tick zero, not at the horizon.
    engine._advance_to(horizon_s)
    row = metrics(engine)
    assigned = sum(j.assigned_s is not None for j in engine.jobs)
    done = row['completed_transports']
    active = sum(a.job is not None and a.job.delivered_s is None for a in engine.agents)
    conserved = len(engine.jobs) == len(engine.pending) + active + done and assigned == active + done
    edges = {tuple(sorted((arc.source, arc.target))) for arc in engine.topology.arcs}
    cycles = len(edges) - len(engine.topology.nodes) + 1
    berth_slots = sum(engine.topology.nodes[node].capacity.slots for node in engine.topology.staging)
    return dict(seed=seed, fleet=n, mode=mode, horizon_s=horizon_s, strict_conservation_ok=conserved,
                 scenario=scenario, independent_cycles=cycles, graph_edges=len(edges),
                 berth_slots=berth_slots, follow_groups=engine._headway_corridor_count,
                 exclusive_groups=engine._exclusive_lock_count, parking=engine._parking_audit,
                backlog=len(engine.pending), od_count=len(engine.od), offered=len(engine.jobs), in_flight=active,
                configured_fleet_mix=dict(Counter(a.vehicle.name for a in engine.agents)),
                asset_origin=engine.spec.asset_origin, topology_source_sha256=engine.spec.asset_sha256, **row)
