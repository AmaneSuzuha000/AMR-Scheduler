"""Paired demand ceiling and realized-wait attribution; diagnostic code is not imported by runtime."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from math import ceil, isclose
from statistics import mean

from amr_sched.rf_mars.simulator import Simulator
from amr_sched.rf_mars.kitting_dag import WagonState
from amr_sched.rf_mars.schema import STAGES
from amr_sched.unified_runtime.integrated_model import BOGIE_BLOCKS
from experiments.v260_integrated_prod_logistics.regimes import build_workload
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine, _GuardedCalendar
from amr_sched.unified_runtime.spatiotemporal_planner import T0
from experiments.v260_integrated_prod_logistics.runtime_study import digest, dump
from .run_p2_p3_traffic_ladder import HERE, REGIMES, production
from .saturated_traffic_benchmark import SEEDS, run_saturated


class NoWaitCalendar(_GuardedCalendar):
    def plan(self, steps, ready, owner, *, start_node=None, audit=None, footprint=3, latest_departure=None):
        return ceil(ready), None, ((), ())


class TravelOnlyEngine(RFMarsEngine):
    """Infeasible traffic relaxation on the same graph; not an executable policy."""
    def _commit_trajectory(self, *args, **kwargs):
        pass

    def _enter(self, agent, resource):
        self.occupants[resource][agent.id] = agent.vehicle.footprint
        agent.resource = resource
        if resource.startswith('lane:'):
            self.moving += 1
            self.peak_moving = max(self.peak_moving, self.moving)
            self.traffic_counts[resource] += 1
            agent.legs += 1

    _exit = Simulator._exit

    def _begin_step(self, agent, step):
        if step.milestone == 'home':
            self.tour_returns[agent.job.id] = self.now
        Simulator._begin_step(self, agent, step)


def install_ceiling(e):
    assert type(e) is RFMarsEngine and e.traffic_planner_mode == T0 and e.now == 0 and not e.jobs
    assert not e.closures, 'Only the registered no-shock calibrated study is supported'
    e.__class__ = TravelOnlyEngine
    e.calendar.__class__ = NoWaitCalendar


class Sensitivity:
    """Matched shadow queries on the live T0 trace; no relaxed lease is committed."""
    def __init__(self, engine):
        self.total = self.queries = 0
        self.saved = Counter()
        self.negative = Counter()
        self.engine = engine
        self.original = engine._commit_trajectory
        # Plain function: session checkpointing does not deep-copy the diagnostic
        # shadow calendars or their native reservation owners.
        engine._commit_trajectory = lambda *args, **kw: self.commit(*args, **kw)
        self.shadows = {}
        live = engine.calendar
        predicates = {
            'parking_charging_access_2': lambda key: 'parking_charging_access_2' in key,
            'bay_spur_group': lambda key: key.startswith('group:bay_spur_'),
            'bay_spur_conflicts': lambda key: key.startswith('conflict:') and 'bay_spur_' in key,
        }
        joint = 'parking_access_2 + opposing_corridor'
        for label, families in (
                ('parking_charging_access_2', ('parking_charging_access_2',)),
                ('bay_spur_group', ('bay_spur_group',)),
                ('bay_spur_conflicts', ('bay_spur_conflicts',)),
                ('opposing_corridor', ()),
                (joint, ('parking_charging_access_2',)),
                (joint + ' + bay_spur_group + bay_spur_conflicts', tuple(predicates))):
            locks = {lane: tuple((key, pad) for key, pad in keys
                                 if not any(predicates[family](key) for family in families))
                     for lane, keys in live.locks.items()}
            shadow = _GuardedCalendar((), locks, live.table_type, live.follow_meta, live.follow_directions)
            shadow.bookings = live.bookings
            shadow.closures = live.closures
            self.shadows[label] = shadow

    def commit(self, agent, job, selected, epoch, *, start_node=None):
        e = self.engine
        departure_wait = selected.depart_s - ceil(e.now)
        if departure_wait > 0:
            self.queries += 1
            self.total += departure_wait
            for label, shadow in self.shadows.items():
                live_rows = e.calendar.follow_bookings
                shadow.follow_bookings = ({k: v for k, v in live_rows.items() if not k.startswith('corridor:')}
                                          if 'opposing_corridor' in label else live_rows)
                at, _, _ = shadow.plan(selected.steps, e.now, str(job.id), start_node=start_node or agent.home,
                                       footprint=agent.vehicle.footprint)
                gain = selected.depart_s - at
                self.saved[label] += max(0, gain)
                self.negative[label] += min(0, gain)
        self.original(agent, job, selected, epoch, start_node=start_node)

    def result(self):
        return dict(non_promotable_diagnostic=True, mechanism='single and joint lock deletions on identical pre-commit snapshots without execution',
                    delayed_queries=self.queries, selected_scheduled_wait_s=self.total,
                    positive_seconds=dict(self.saved), negative_seconds=dict(self.negative),
                    signed_fraction={k: (self.saved[k] + self.negative[k]) / self.total if self.total else 0.
                                     for k in self.shadows})


def family(row):
    r = row['resource']
    if r.startswith('conflict:') and 'parking' in r:
        return 'parking_access'
    if r.startswith('group:bay_spur_'):
        return 'bay_spur'
    if r.startswith(('group:intersection_', 'conflict:')):
        return 'arterial_intersection'
    if row['reason'] == 'opposing_corridor':
        return 'opposing_corridor'
    if r.startswith('follow_gate:'):
        return 'follow_gate'
    if r.startswith('node:'):
        return 'node'
    return 'other_lane'


LEGS = {1: 'leg1_deadhead_to_pickup', 2: 'leg2_loaded_pickup_to_dropoff', 3: 'leg3_return_to_home'}


def breakdown(rows):
    resources, legs, cross = Counter(), Counter(), defaultdict(Counter)
    for row in rows:
        key, leg, seconds = family(row), LEGS[row['leg']], row['seconds']
        resources[key] += seconds
        legs[leg] += seconds
        cross[key][leg] += seconds
    return dict(by_family=dict(resources), by_binding_leg=dict(legs), by_family_and_leg={k: dict(v) for k, v in cross.items()},
                later_leg_rigid_shift_s=sum(legs[LEGS[i]] for i in (2, 3)))


def reconciliation(e):
    a = e.event_time_accounting()
    first = a['selected_plan_first_conflict_wait_s']
    inc = a['selected_plan_incremental_shift_s']
    selected, incremental = sum(r['seconds'] for r in first), sum(r['seconds'] for r in inc)
    zero = a['zero_conflict_wait_s']
    realized = a['waiting_reservation_s']
    residual = selected + zero - realized
    if abs(residual) > 1e-6 or not isclose(selected, incremental, rel_tol=0., abs_tol=1e-6):
        raise AssertionError(f'actual waiting population mismatch: {selected=}, {zero=}, {realized=}, {incremental=}')
    return dict(primary_plan_first_conflict_wait_s=a['primary_plan_first_conflict_wait_s'],
                primary_scheduled_wait_s=sum(a['primary_plan_first_conflict_wait_s'].values()),
                selected_plan_first_conflict_wait_s=selected, zero_conflict_wait_s=zero,
                realized_departure_wait_s=realized, residual_s=residual, per_resource=first,
                first_blocker=breakdown(first), incremental_binding_shifts=breakdown(inc),
                incremental_details=inc, primary_attribution=breakdown(a['primary_plan_first_conflict_attribution_s']))


def worker(case):
    kind, key, seed = case
    probes = []
    install = lambda e: probes.append(Sensitivity(e))
    if kind == 'saturated':
        return dict(kind=kind, fixed_g3=run_saturated(seed, key, T0, configure=install if key == 100 else None),
                    lock_sensitivity=probes[0].result() if probes else None)
    fixed, e = production(seed, key, T0, configure=install if key == 'R2_Cal' else None)
    # Freeze the exact offered station workload *before* reevaluating travel.
    # Stage starts and bay queue dwell are outcomes, not a replay input.
    offered = build_workload(seed, REGIMES[key])
    stages = (*STAGES, *BOGIE_BLOCKS)
    work = {(wid, stage): e._duration(WagonState(spec), stage)
            for spec in offered.wagons for wid in (spec.id,) for stage in stages}
    def install_replay(engine):
        assert engine._exogenous_arrivals == e._exogenous_arrivals
        install_ceiling(engine)
        def duration(wagon, stage):
            return work[wagon.spec.id, stage]
        engine._duration = duration
    lo, relaxed = production(seed, key, T0, configure=install_replay)
    assert fixed['demand_sha256'] == lo['demand_sha256']
    demand = [[wid, e._exogenous_arrivals[wid], repair.value] for wid, repair in sorted(e._repair_classes.items())]
    def service(engine):
        return sorted((wid, stage, bay, start, round(end - start, 8))
                      for wid, stage, bay, start, end in engine.process_intervals)
    a, b = service(e), service(relaxed)
    work_trace = [[wid, stage, seconds] for (wid, stage), seconds in sorted(work.items())]
    endpoints = ('peak_traveling', 'mean_traveling', 'jobs_per_hour', 'wagon_completions',
                 'within_3h_from_disassembly_ratio', 'within_3h_from_arrival_ratio')
    return dict(kind=kind, fixed_g3=fixed, reconciliation=reconciliation(e), wagon_release_trace=demand,
                station_service_trace=dict(fixed_g3=a, travel_only=b, timestamps_endogenous=True,
                                           offered_work_s=work_trace, replayed_work_sha256=digest(work_trace)),
                ceiling=dict(**lo, mode_diagnostic='travel_only_no_calendar_wait', non_promotable_diagnostic=True),
                ceiling_minus_fixed={k: lo[k] - fixed[k] for k in endpoints if lo[k] is not None and fixed[k] is not None},
                lock_sensitivity=probes[0].result() if probes else None)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--workers', default=16, type=int, choices=range(1, 17))
    args = parser.parse_args()
    cases = [(kind, key, seed) for kind, keys in (('saturated', (20, 40, 70, 100)), ('production', REGIMES))
             for key, seed in product(keys, SEEDS)]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(worker, cases))
    recon = [r['reconciliation'] for r in rows if r['kind'] == 'production']
    aggregate = {k: sum(r[k] for r in recon) for k in ('primary_scheduled_wait_s', 'selected_plan_first_conflict_wait_s',
                'zero_conflict_wait_s', 'realized_departure_wait_s', 'residual_s')}
    aggregate['first_blocker'] = breakdown([r for row in recon for r in row['per_resource']])
    aggregate['incremental_binding_shifts'] = breakdown([r for row in recon for r in row['incremental_details']])
    sat = [r['fixed_g3'] for r in rows if r['kind'] == 'saturated']
    keys = ('jobs_per_hour','transport_latency_mean_s','transport_latency_p95_s','peak_traveling','mean_traveling',
            'peak_busy','mean_busy','reservation_wait_share','deadhead_per_completed_transport_s','eligible_job_max_wait_s')
    means = {n: {k: mean(r[k] for r in sat if r['fleet'] == n) for k in keys} for n in (20,40,70,100)}
    dump(HERE / 'p1_traffic_bottleneck_diagnosis.json', dict(run_id='v280_mission_a_fix', seeds=SEEDS,
          workers=args.workers, runs=rows, reconciliation=aggregate, saturated_cell_means=means,
          diagnostic_notes=['The travel-only run is a no-wait diagnostic with matched nominal inputs. Realized station starts, dynamic admissions and coupled WholeLine timing remain endogenous.',
                            'Sensitivity fractions are separate shadow interventions and are not additive.']))
    print(f'{len(rows)} baseline/diagnostic cases; reconciliation {aggregate["residual_s"]:.9f} s', flush=True)


if __name__ == '__main__':
    main()
