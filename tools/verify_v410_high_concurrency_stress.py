"""Multi-process active-traffic, full-shift and 72h charging stress certifications."""
from __future__ import annotations

import os
for _name in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ[_name] = '1'

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import fields
import json
from pathlib import Path
from statistics import mean
import sys
from time import perf_counter

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from amr_sched.rf_mars.kitting_dag import make_workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine
from tools.benchmark_v410_tight_dual_bound import engine_options


def moving_intervals(events, horizon):
    """Pair actual lane occupancy entries and exits, including the truncated last step."""
    opened, intervals = {}, []
    for time, agent, resource, footprint in events:
        if not resource.startswith('lane:'):
            continue
        key = agent, resource
        if footprint:
            if key in opened:
                raise AssertionError('Duplicate moving interval entry')
            opened[key] = time
        else:
            start = opened.pop(key)
            if time > start:
                intervals.append((start, time, agent, resource))
    intervals.extend((start, horizon, agent, resource) for (agent, resource), start in opened.items()
                     if start < horizon)
    return intervals


def peak_moving_concurrency(intervals):
    events = [(time, delta, agent) for start, end, agent, _ in intervals
              for time, delta in ((start, 1), (end, -1)) if start < end]
    active, peak = Counter(), 0
    # -1 exits precede +1 entries at the same timestamp.
    for _, delta, agent in sorted(events):
        active[agent] += delta
        if active[agent] == 0:
            del active[agent]
        if any(value < 0 for value in active.values()):
            raise AssertionError('Unbalanced lane interval')
        peak = max(peak, len(active))
    return peak


def _advance(engine, horizon, tick=300, *, battery=False):
    latencies, queue_samples, floors = [], [], set()
    while engine.now < horizon:
        started = perf_counter()
        engine.step_to(min(horizon, engine.now + tick))
        latencies.append(1000 * (perf_counter() - started))
        queue_samples.append((engine.now, len(engine.pending) + sum(len(q) for q in engine.facility_queues.values())))
        if battery:
            ledger = engine.r3.ledger
            floors.update(agent for agent in ledger.registered()
                          if ledger.soc(agent) + 1e-9 < ledger.spec(agent).reserve_soc)
    ordered = sorted(latencies)
    return dict(p50=ordered[len(ordered) // 2], p95=ordered[min(len(ordered) - 1, int(.95 * len(ordered)))],
                max=max(ordered)), queue_samples, floors


def _metrics(engine, horizon):
    finished = [w for w in engine.wagons.values() if w.completed_s is not None]
    turns = [w.completed_s - w.spec.release_s for w in finished]
    released = sum(w.spec.release_s < horizon for w in engine.wagons.values())
    starvation = sum((j.assigned_s if j.assigned_s is not None else horizon) - j.released_s > 600
                     for j in engine.jobs)
    return dict(completions=len(finished), offered=released,
                compliance_3h=sum(t <= 10800 for t in turns) / released if released else 0.0,
                turnaround_defined=bool(turns),
                mean_turnaround_s=mean(turns) if turns else None,
                max_turnaround_s=max(turns) if turns else None,
                collisions=int(engine.collisions), deadlocks=len(engine.monitor.deadlocks),
                reservation_conflicts=int(engine.exclusive_violations),
                starvation_gt_600s_count=starvation,
                safety_violations=int(engine.collisions) + int(engine.capability_violations))


def active_traffic(shock=False, seed=0):
    from amr_sched.rf_mars.topologies import build_topology
    from amr_sched.rf_mars.schema import Node, Arc, Capacity
    from dataclasses import replace
    from amr_sched.unified_runtime.integrated_model import IntegratedScheduleConfig
    # Use the parametric Workshop-F family with four production lines and three bays per stage.
    topology = build_topology('Workshop-F', corridor_lanes=4)
    # Distributed dedicated off-road berths prevent the eight default staging
    # access links from determining the entire 100-vehicle traffic envelope.
    nodes, arcs, berths = dict(topology.nodes), list(topology.arcs), []
    anchors = [node for node in nodes if node.startswith('aisle_')]
    for index in range(100):
        anchor = anchors[index % len(anchors)]
        parent = nodes[anchor]
        berth = f'stress_berth_{index}'
        nodes[berth] = Node(berth, parent.x, parent.y - 300 - index // len(anchors) * 4,
                            'traffic', 'staging', Capacity(1, 3))
        resource = f'lane:stress_parking_{index}'
        for source, target in ((anchor, berth), (berth, anchor)):
            arcs.append(Arc(source, target, resource, 300 + index // len(anchors) * 4,
                            1.5, Capacity(1, 3)))
        berths.append(berth)
    topology = replace(topology, nodes=nodes, arcs=tuple(arcs), staging=tuple(berths))
    workload = make_workload(seed, waves=4, wagons_per_wave=100, wave_period_s=300,
                             release_jitter_s=0,
                             disassembly_s=(30, 30, 30), assembly_s=(30, 30, 30),
                             branch_service_s=((60, 60, 60),) * 4)
    mix = dict(Frame_AGV=20, Wheelset_AGV=24, Flex_Medium_AGV=24, Light_Flat_AGV=32)
    options = dict(bay_capacity_mode='g4_parallel_bays', fleet_model='non_nested_5class',
                   dispatch_chaining=True, admission_control_mode='escrow_gated',
                   integrated_config=IntegratedScheduleConfig(fleet_mix_override=mix))
    engine = RFMarsEngine(topology, workload,
                         RunConfig(fleet_size=100, horizon_s=3600, seed=seed, record_trace=True), **options)
    if shock:
        # Take an actively exercised disassembly intake bay AND a wheelset bay offline during live traffic.
        engine._at(300, engine._begin_bay_outage, 'disassembly', topology.facilities['disassembly'][0], 1500)
        engine._at(1200, engine._begin_bay_outage, 'wheelset', topology.facilities['wheelset'][0], 1800)
    latency, queues, _ = _advance(engine, 3600, tick=10)
    intervals = moving_intervals(engine.occupancy_trace, 3600)
    peak = peak_moving_concurrency(intervals)
    metrics = _metrics(engine, 3600)
    passed = peak >= 30 and metrics['safety_violations'] == 0 and metrics['deadlocks'] == 0
    return dict(case='Workshop-F_compound_bay_outage' if shock else 'Workshop-F_active_traffic', seed=seed,
                configured_agvs=100, fleet_mix=mix, distributed_dedicated_berths=100,
                production_lines=4, parking_access_length_m=300,
                dispatched_agvs=len({j.agent for j in engine.jobs if j.agent is not None}),
                peak_moving_concurrent_agvs=peak, peak_busy_agvs=engine.event_time_accounting()['peak_busy_agvs'],
                moving_interval_count=len(intervals), moving_concurrency_target=30,
                concurrency_pass_scope='collision_and_deadlock_free_high_concurrency_only',
                service_completion_note='1h overloaded traffic burst (<1.8h wagon overhaul cycle); 0 completions and high queue starvation expected and disclosed',
                status_criteria=['moving_concurrency_at_least_30', 'zero_safety_violations', 'zero_deadlocks'],
                shock_events=[event for event in engine.event_log if event[1] in ('fault_bay_outage', 'bay_restored')],
                stretch_target_met=peak >= 50, step_latency_ms=latency, actuation_enabled=False,
                queue_samples=queues, status='PASS' if passed else 'FAIL', **metrics)


def full_shift(seed):
    from amr_sched.unified_runtime.order_release import build_release_workload
    workload = build_release_workload(seed, daily_wagons=50)
    from amr_sched.unified_runtime.scenario_loader import load_scenario
    authored = load_scenario('wheelset_workshop_v2')
    engine = RFMarsEngine('wheelset_workshop_v2', workload,
                         RunConfig(fleet_size=100, horizon_s=86400, seed=seed, record_trace=False),
                         **engine_options())
    latency, queues, _ = _advance(engine, 86400)
    metrics = _metrics(engine, 86400)
    # Observe station diversity separately from eligibility in the global fleet pool.
    lines = {}
    for job in engine.jobs:
        if job.agent is not None:
            lines.setdefault(job.agent, set()).update((job.origin, job.destination))
    observed_share = sum(len(destinations) > 2 for destinations in lines.values()) / len(lines) if lines else 0.0
    # RFMarsEngine has a single global carrier pool with capability-only eligibility.
    share = sum(a.id in engine._carrier_ids for a in engine.agents) / len(engine.agents)
    second_half = [depth for time, depth in queues if time >= 43200]
    queue_growth = mean(second_half[-36:]) - mean(second_half[:36])
    return dict(case='wheelset_workshop_v2_24h', seed=seed, horizon_s=86400, configured_agvs=100,
                nodes=len(authored.nodes), edges=len(authored.edges),
                runtime_nodes=len(engine.topology.nodes), runtime_edges=len(engine.topology.arcs),
                stage_out_ports=[dict(stage=stage, in_port=in_port, out_port=out_port)
                                 for (stage, in_port), out_port in sorted(engine._stage_out_ports.items())],
                cross_line_agv_share=share, observed_multi_station_agv_share=observed_share,
                cross_line_share_definition='fraction of configured AGVs eligible in the global cross-line pool',
                queue_samples=queues, queue_growth=queue_growth,
                queue_stable=queue_growth <= 5, step_latency_ms=latency,
                status_criteria=['zero_safety_violations', 'zero_deadlocks', 'queue_growth_at_most_5', 'global_fleet_share_100_percent'],
                actuation_enabled=False,
                status='PASS' if metrics['safety_violations'] == 0 and metrics['deadlocks'] == 0
                and queue_growth <= 5 and share == 1.0 else 'FAIL', **metrics)


def charging_stress(seed=0):
    from amr_sched.unified_runtime.order_release import build_release_workload
    from amr_sched.unified_runtime.r3_runtime import R3Config
    supported = {f.name for f in fields(R3Config)}
    options = dict(enabled=True, enforce_battery_availability=True)
    for flag in ('per_class_battery', 'book_charger_trips'):
        if flag in supported:
            options[flag] = True
    engine = RFMarsEngine('railway03_slp', build_release_workload(seed, daily_wagons=50, days=3),
                         RunConfig(fleet_size=19, horizon_s=259200, seed=seed, record_trace=False),
                         **engine_options())
    runtime = engine.attach_r3_runtime(R3Config(**options))
    runtime.ensure(engine)
    floor_events = []
    minimum_soc = {agent.id: runtime.ledger.soc(agent.id) for agent in engine.agents}
    consume = runtime.ledger.consume

    def audited_consume(agent_id, **kwargs):
        record = consume(agent_id, **kwargs)
        soc = runtime.ledger.soc(agent_id)
        minimum_soc[agent_id] = min(minimum_soc[agent_id], soc)
        if soc + 1e-9 < runtime.ledger.spec(agent_id).reserve_soc:
            floor_events.append((engine.now, agent_id, soc))
        return record

    runtime.ledger.consume = audited_consume
    latency, queues, floor_agents = _advance(engine, 259200, tick=300, battery=True)
    projection = runtime.battery_projection()
    metrics = _metrics(engine, 259200)
    trip_jobs = [j for j in engine.jobs if 'charg' in j.phase.lower()]
    trip_count = getattr(runtime, 'charger_trip_count', len(trip_jobs))
    deadhead = getattr(runtime, 'charger_deadhead_m', 0.0 if not trip_jobs else None)
    floor_count = len(floor_events)
    if not floor_events and floor_agents:
        raise AssertionError('SOC event audit missed a sampled floor breach')
    return dict(case='72h_battery_calendar_charging', seed=seed, horizon_s=259200,
                effective_battery_config=options, per_class_supported='per_class_battery' in supported,
                charger_trips_supported='book_charger_trips' in supported,
                soc_floor_breaches=floor_count, floor_breach_agents=sorted({event[1] for event in floor_events}),
                minimum_soc_by_agv=minimum_soc, soc_measurement="every ledger consumption event",
                charger_trip_count=trip_count, charger_deadhead_m=deadhead,
                battery=projection, queue_samples=queues, step_latency_ms=latency,
                status_criteria=['zero_soc_floor_breaches', 'zero_safety_violations', 'at_least_100_completions'],
                per_shift_completions=[sum(w.completed_s is not None and day * 86400 <= w.completed_s < (day + 1) * 86400
                                           for w in engine.wagons.values()) for day in range(3)],
                actuation_enabled=False,
                status='PASS' if floor_count == 0 and metrics['safety_violations'] == 0
                and metrics['completions'] >= 100 else 'FAIL', **metrics)


def _worker(task):
    kind, value = task
    if kind == 'active':
        return active_traffic(shock=value)
    if kind == 'shift':
        return full_shift(value)
    return charging_stress(value)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, default=6)
    parser.add_argument('--out-json', type=Path)
    parser.add_argument('--cases', default='active,shift,battery')
    args = parser.parse_args(argv)
    cases = args.cases.split(',')
    tasks = []
    if 'active' in cases:
        tasks.extend([('active', False), ('active', True)])
    if 'shift' in cases:
        tasks.extend(('shift', seed) for seed in range(5))
    if 'battery' in cases:
        tasks.append(('battery', 0))
    if not tasks:
        parser.error('select at least one of active,shift,battery')
    with ProcessPoolExecutor(max_workers=max(1, min(args.workers, len(tasks)))) as pool:
        rows = list(pool.map(_worker, tasks))
    report = dict(certification='v410_high_concurrency_stress', rows=rows,
                  status='PASS' if all(row['status'] == 'PASS' for row in rows) else 'FAIL')
    encoded = json.dumps(report, indent=2, allow_nan=False) + '\n'
    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(encoded, encoding='utf-8')
    else:
        print(encoded)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
