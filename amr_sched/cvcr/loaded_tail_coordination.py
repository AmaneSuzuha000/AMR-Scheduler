"""Coordinate unexecuted loaded tails in an unobstructed two-robot SIL snapshot."""
from __future__ import annotations

from amr_sched.entities import AgvState, TaskStatus
from amr_sched.network import NodeKind
from amr_sched.reschedule import ReschedulePolicy
from amr_sched.reservation import Interval


def _overlaps(start: int, end: int, other_start: int, other_end: int) -> bool:
    return start < other_end and other_start < end


def coordinate_loaded_tails(sim, snapshot, leader, yielder, repairs, locks, assignment):
    """Return adjusted reservations and unload ticks for a supported empty-table case.

    The destination lock already denies early entry at runtime. No movement gate,
    existing reservation, or loaded task commitment is changed here.
    """
    if (sim is None or sim._step_cursor != snapshot.tick or snapshot.execution_feedback is not None
            or snapshot.reservations or sim.executions or sim.handlings or sim.inventory is not None
            or sim._perturbation_model is not None or sim._closed_corridors or sim._faulted_agvs
            or sim._transit or sim._operator_paused or sim._process_holds or sim.config.idle_retreat
            or sim.config.reschedule_policy is not ReschedulePolicy.NONE or sim._traffic_weights_q3
            or sim._guide_corridors or sim._admitted_agvs is not None
            or not getattr(sim.planner, 'reservations_aware', False)):
        return None
    robots = {agv.agv_id: agv for agv in sim.agvs}
    if set(robots) != {leader, yielder} or set(repairs) != set(robots) or set(locks or {}) != {leader}:
        return None
    net, tick = sim.network, snapshot.tick
    horizon = sim.config.max_steps
    if (horizon <= tick or sim._res.snapshot(tick, horizon) or any(sim._res.pins().values())
            or any(sim._res.edge_conflicts(u, v, Interval(tick, horizon)) for u, v in net.edges)):
        return None

    tasks = {}
    route_nodes = {}
    for aid, repair in repairs.items():
        agv = robots[aid]
        job = sim._jobs.get(aid)
        task = sim._task_by_id.get(repair['task_id'])
        hops = repair['hops']
        if (repair['kind'] != 'picked_reroute' or task is None or not hops
                or agv.state is not AgvState.TO_DROPOFF or job is None or job.leg != 'to_dropoff'
                or job.idx != 0 or job.return_urgent_id or sim._load_end.get(aid, 0) > tick
                or task.status is not TaskStatus.PICKED or task.assigned_agv != aid
                or task.release_step > tick or task.pickup_step is None or task.pickup_step > tick
                or agv.cur_task != task.task_id or job.task_id != task.task_id
                or assignment.get(task.task_id) != aid or task.dropoff != repair['goal']
                or repair.get('min_reserve_hops', 0) < len(hops)):
            return None
        here, ready = agv.cur_node, tick
        nodes = [here]
        for u, v, depart, arrive in hops:
            if (u != here or v in nodes or not net.has_edge(u, v) or depart < ready
                    or arrive >= horizon or arrive - depart != sim._hop_steps(u, v)
                    or (aid == leader and depart != ready)):
                return None
            nodes.append(v)
            here, ready = v, arrive
        if here != task.dropoff:
            return None
        tasks[aid], route_nodes[aid] = task, nodes
    if set(assignment) != {task.task_id for task in tasks.values()} or len(sim.tasks) != len(tasks):
        return None

    lead, yield_ = repairs[leader], repairs[yielder]
    lead_nodes, yield_nodes = route_nodes[leader], route_nodes[yielder]
    parked = yield_nodes[0]
    if (parked in lead_nodes or lead_nodes[0] in yield_nodes or lead_nodes[-1] in yield_nodes
            or yield_nodes[-1] in lead_nodes or net.node(parked).kind != NodeKind.BUFFER
            or net.node(parked).capacity <= 1 or yield_.get('extra_node_locks')):
        return None
    original_locks = locks[leader]
    if (lead.get('extra_node_locks') != original_locks
            or any(nd not in lead_nodes or nd == parked or net.node(nd).capacity != 1
                   or start != tick or end <= start for nd, start, end in original_locks)):
        return None
    first = yield_['hops'][0]
    lock_end = max((end for nd, _, end in original_locks if nd == first[1]), default=tick)
    if not first[3] < lock_end or lock_end < lead['hops'][-1][3]:
        return None
    # This is the first admissible arrival at the locked node. Require the rest
    # to execute continuously rather than predicting how runtime would handle a gap.
    ready = lock_end - (first[3] - first[2])
    if ready < first[2]:
        return None
    shifted = []
    for u, v, depart, arrive in yield_['hops']:
        if ready < depart:
            return None
        end = ready + (arrive - depart)
        shifted.append((u, v, ready, end))
        ready = end

    unload = {aid:sim._unload_steps(task) for aid,task in tasks.items()}
    arrival = {leader:lead['hops'][-1][3], yielder:shifted[-1][3]}
    unload_ticks = {tasks[aid].task_id: tick_arrive + unload[aid] for aid,tick_arrive in arrival.items()}
    if max(unload_ticks.values()) + 1 >= horizon:
        return None
    for i, (u, v, start, end) in enumerate(shifted):
        dwell = unload[yielder] if i == len(shifted) - 1 else 1
        for nd, lo, hi in original_locks:
            if v == nd and _overlaps(end, end + dwell, lo, hi):
                return None
        for a, b, lo, hi in lead['hops']:
            if (u, v) in ((a, b), (b, a)) and _overlaps(start, end, lo, hi):
                return None
            if v == b and net.node(v).capacity == 1 and _overlaps(end, end + dwell, hi, hi + 1):
                return None
    return {**repairs, yielder: {**yield_, 'hops': shifted}}, unload_ticks
