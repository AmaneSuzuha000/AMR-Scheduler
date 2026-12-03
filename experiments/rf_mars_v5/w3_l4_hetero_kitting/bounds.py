"""Certified upper bound on on-time wagons in a dispatch-independent relaxation."""
from collections import defaultdict

from amr_sched.rf_mars.hetero_fleet import HEAVY
from amr_sched.rf_mars.kitting_dag import TURNAROUND_TARGET_S
from amr_sched.rf_mars.traffic import RoadRouter


def _maximum_on_time(jobs):
    """Exact single-bay subset DP for jobs with release times and individual due dates."""
    size = 1 << len(jobs)
    finish = [float('inf')] * size
    finish[0] = 0
    best = 0
    for subset, _ in enumerate(finish):
        end = finish[subset]
        if end == float('inf'):
            continue
        best = max(best, subset.bit_count())
        for i, (release, processing, deadline) in enumerate(jobs):
            bit = 1 << i
            if not subset & bit:
                when = max(release, end) + processing
                target = subset | bit
                if when <= deadline and when < finish[target]:
                    finish[target] = when
    return best


def bogie_service_bound(topology, workload, config, critical_path_bound):
    """Retain exact FIFO disassembly and bogie bay capacity, relax other work and traffic."""
    router = RoadRouter(topology)
    ordered = sorted((w for w in workload.wagons if w.release_s < config.horizon_s),
                     key=lambda w: (w.release_s, w.id))
    disassembly_ends = defaultdict(int)
    bays = defaultdict(list)
    for i, (wagon, lower) in enumerate(zip(ordered, critical_path_bound)):
        disassembly, bogie, assembly = (topology.facilities[stage][i % len(topology.facilities[stage])]
                                        for stage in ('disassembly', 'bogie', 'assembly'))
        disassembly_done = max(disassembly_ends[disassembly], wagon.release_s) + wagon.disassembly_s
        disassembly_ends[disassembly] = disassembly_done
        limit = wagon.release_s + TURNAROUND_TARGET_S
        if limit > config.horizon_s or lower is None or lower > TURNAROUND_TARGET_S:
            continue
        out_time = router.distance(HEAVY, disassembly, bogie)
        return_time = router.distance(HEAVY, bogie, assembly)
        if out_time is None or return_time is None:
            continue
        dock = 2 * HEAVY.dock_s - 1
        start = disassembly_done + out_time + dock
        due = limit - wagon.assembly_s - return_time - dock
        service = wagon.service_s[0]
        if start + service <= due:
            bays[bogie].append((start, service, due))
    upper = 0
    maximum_group = 0
    for jobs in bays.values():
        cluster = []
        latest_due = 0
        for job in sorted(jobs):
            if cluster and job[0] >= latest_due:
                upper += _maximum_on_time(cluster)
                maximum_group = max(maximum_group, len(cluster))
                cluster = []
                latest_due = 0
            cluster.append(job)
            latest_due = max(latest_due, job[2])
        upper += _maximum_on_time(cluster)
        maximum_group = max(maximum_group, len(cluster))
    return {'within_3h_bogie_service_upper_bound': upper, 'largest_bay_dp_group': maximum_group}
