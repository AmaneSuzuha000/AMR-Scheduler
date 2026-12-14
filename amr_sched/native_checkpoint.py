"""Versioned data-only checkpoint codec for exact native SIPP simulator owners."""
from __future__ import annotations

from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import math

from amr_sched.entities import Agv, AgvState, Task, TaskStatus
from amr_sched.planners import rust_spacetime_astar as native_planner
from amr_sched import rust_reservation
from amr_sched.reservation import Interval
from amr_sched.simulation import Hop, _Job

SCHEMA = 'amr.native-sipp-checkpoint.v1'
TABLE = rust_reservation.RustReservationTable
PLANNER = native_planner.RustSpaceTimeAStarPlanner
CONFIG = {'max_speed', 'dt', 'tie_break_noise', '_seed', 'max_expansions', 'use_sipp'}
DERIVED_PLANNER_FIELDS = {'_planner', '_cached_graph_net_id', '_cached_graph_ptr', '_idx_map',
                          '_names_by_idx', '_buf_cap', '_out_nodes_buf', '_out_arr_buf', '_blocker_buf',
                          '_time_aware', '_applied_traffic_sig', '_applied_guide_sig'}
TABLE_FIELDS = {'_ptr', '_track_shadow', '_pinned_nodes', '_pinned_edges', '_node', '_edge'}
# One native conflict-query window reserved outside all supported finite spans.
PIN_WINDOW = Interval(2**63 - 2, 2**63 - 1)


def require(condition, reason):
    if not condition:
        raise ValueError('native checkpoint: ' + reason)


def active(sim):
    """Keep portable Python checkpoints; refuse unfamiliar opaque planner layouts."""
    table, planner = sim._res, sim.planner
    if not isinstance(table, TABLE) and not ({'_ptr', '_planner', '_cached_graph_ptr'} & vars(planner).keys()):
        return False
    require(type(table) is TABLE and type(planner) is PLANNER and planner.use_sipp is True,
            'unsupported planner/reservation combination; exact native SIPP and table required')
    require(table._track_shadow is True, 'zero-shadow table has no exact native export')
    require(set(vars(table)) == TABLE_FIELDS and set(vars(planner)) == CONFIG | DERIVED_PLANNER_FIELDS | {'last_expansions'},
            'native wrapper state layout differs')
    require(bool(table._ptr) and bool(planner._planner), 'native owner unavailable')
    return True


@lru_cache(maxsize=4)
def file_sha(path, size, mtime_ns):
    return sha256(Path(path).read_bytes()).hexdigest()


def identity(sim):
    planner = sim.planner
    configs = {name: getattr(planner, name) for name in sorted(CONFIG)}
    def binary(path):
        resolved = Path(path).resolve()
        stat = resolved.stat()
        return file_sha(str(resolved), stat.st_size, stat.st_mtime_ns)
    return {'schema': SCHEMA, 'config': configs,
            'library_sha256': {'planner': binary(native_planner._PLANNER_LIB_PATH),
                               'reservation': binary(rust_reservation._LIB_PATH)}}


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def safe_label(label):
    return (type(label) is str and bool(label) and label == label.strip()
            and not any(c in label for c in ('\x00', ',', '->', '\t', '\r', '\n')))


def road(sim, edge):
    return (type(edge) is tuple and len(edge) == 2 and all(safe_label(v) and v in sim.network.nodes for v in edge)
            and (sim.network.has_edge(*edge) or sim.network.has_edge(*edge[::-1])))


def overlay_guard(state, planner=None):
    require(not state.get('_traffic_weights_q3') and not state.get('_guide_corridors')
            and (planner is None or (not planner._applied_traffic_sig and not planner._applied_guide_sig
                                     and planner._time_aware is False)),
            'traffic, guide or time-aware graph overlays are not supported')


def table_data(table):
    return {'schema': SCHEMA,
            'nodes': {key: list(rows) for key, rows in table._node.items() if rows},
            'edges': {key: list(rows) for key, rows in table._edge.items() if rows},
            'pinned_nodes': {key: set(owners) for key, owners in table._pinned_nodes.items() if owners},
            'pinned_edges': {key: set(owners) for key, owners in table._pinned_edges.items() if owners},
            'count': table.total_reservations()}


def validate_table(sim, payload):
    require(type(payload) is dict and set(payload) == {'schema','nodes','edges','pinned_nodes','pinned_edges','count'}
            and payload['schema'] == SCHEMA, 'reservation schema differs; legacy native payloads are refused')
    node_ok = lambda key: safe_label(key) and key in sim.network.nodes
    robots = set(sim.executions)
    require(all(safe_label(r) for r in robots), 'unsupported robot identifier')
    total = 0
    for key, check in (('nodes', node_ok), ('edges', lambda edge: road(sim, edge))):
        require(type(payload[key]) is dict, 'reservation rows must be mapped by resource')
        for resource, rows in payload[key].items():
            require(check(resource) and type(rows) is list and bool(rows), 'unknown reservation resource or row list')
            for row in rows:
                require(type(row) is tuple and len(row) == 2 and type(row[0]) is Interval
                        and type(row[0].start) is int and type(row[0].end) is int
                        and 0 <= row[0].start < row[0].end <= PIN_WINDOW.start
                        and safe_label(row[1]) and row[1] in robots, 'malformed finite reservation')
            total += len(rows)
    require(type(payload['count']) is int and total == payload['count'], 'native finite count and shadow differ')
    for key, check in (('pinned_nodes', node_ok), ('pinned_edges', lambda edge: road(sim, edge))):
        require(type(payload[key]) is dict, 'pin ownership must be a resource mapping')
        for resource, owners in payload[key].items():
            require(check(resource) and type(owners) is set and bool(owners) and owners <= robots,
                    'unknown pin resource or owner')


def verify_native_view(sim, table, payload):
    require(table.total_reservations() == payload['count'], 'native finite count and shadow differ')
    for nodes in (True, False):
        rows = payload['nodes' if nodes else 'edges']
        pins = payload['pinned_nodes' if nodes else 'pinned_edges']
        all_resources = (set(sim.network.nodes) if nodes else
                         set(sim.network.edges) | {(d, s) for s, d in sim.network.edges})
        query = table.node_conflicts if nodes else table.edge_conflicts
        for resource in all_resources:
            args = (resource,) if nodes else resource
            expected = pins.get(resource, set())
            require(set(query(*args, PIN_WINDOW)) == expected, 'native pin query and shadow differ')
            intervals = rows.get(resource, ())
            for span, _ in intervals:
                owners = expected | {o for iv, o in intervals if iv.overlaps(span)}
                require(set(query(*args, span)) == owners, 'native finite query and shadow differ')


def capture_native(sim):
    overlay_guard(vars(sim), sim.planner)
    table = table_data(sim._res)
    validate_table(sim, table)
    verify_native_view(sim, sim._res, table)
    return table, {'schema': SCHEMA, 'owner': identity(sim), 'last_expansions': sim.planner.last_expansions}


def require_state(sim, data, recorded):
    state = data['state']
    overlay_guard(state)
    require(type(state['_operator_paused']) is bool and type(state['_step_cursor']) is int
            and 0 <= state['_step_cursor'] <= sim.config.max_steps
            and all(type(state[k]) is int and state[k] >= 0 for k in (
                '_fleet_revision', '_reservation_revision', '_production_revision')), 'malformed scheduler clock or versions')
    require(type(state['tasks']) is list and all(type(t) is Task and type(t.status) is TaskStatus
            and safe_label(t.task_id) and t.pickup in sim.network.nodes and t.dropoff in sim.network.nodes
            and (t.assigned_agv is None or t.assigned_agv in recorded) for t in state['tasks']), 'malformed retained tasks')
    tasks = {t.task_id: t for t in state['tasks']}
    require(type(state['agvs']) is list and all(type(a) is Agv and a.cur_node in sim.network.nodes
            and type(a.state) is AgvState for a in state['agvs']) and type(state['_jobs']) is dict
            and type(state['_transit']) is dict, 'malformed retained AGVs, jobs or transits')
    jobs, transits = state['_jobs'], state['_transit']
    require(set(transits) <= set(jobs) <= set(recorded), 'unexpected retained job or transit owner')
    expected_nodes, expected_edges = defaultdict(set), defaultdict(set)
    for agv in state['agvs']:
        robot = agv.agv_id
        gate = recorded[robot]
        current = sim.executions[robot]
        old_identity = gate['identity']
        require(type(old_identity) is dict and old_identity.keys() == current.identity.keys()
                and all(v == old_identity[k] for k, v in current.identity.items() if k != 'run_id')
                and safe_label(old_identity['run_id']), 'foreign execution authority')
        require(all(gate[k] == getattr(current, k) for k in ('namespace_routes','start_xy','timeout','tolerance'))
                and type(gate['revision']) is int and gate['revision'] >= 0
                and type(gate['bound']) is bool and type(gate['stopped']) is bool
                and gate['state'] in {'unbound','idle','moving','arrived','fault'}
                and type(gate['_outbox']) is list, 'malformed gate settings or revision')
        job, transit = jobs.get(robot), transits.get(robot)
        require((job is None) == (agv.cur_task is None), 'retained job and AGV disagree')
        if job is not None:
            require(type(job) is _Job and job.task_id in tasks and job.task_id == agv.cur_task
                    and tasks[job.task_id].assigned_agv == robot and job.leg in {'to_pickup','to_dropoff'}
                    and (tasks[job.task_id].status is TaskStatus.PICKED if job.leg == 'to_dropoff' else
                         tasks[job.task_id].status is TaskStatus.ASSIGNED)
                    and job.goal in sim.network.nodes and type(job.hops) is list
                    and type(job.idx) is int and 0 <= job.idx <= len(job.hops)
                    and type(job.reserved_upto) is int and 0 <= job.reserved_upto <= len(job.hops)
                    and all(type(h) is Hop and road(sim, (h.src,h.dst)) and type(h.depart) is int
                            and type(h.arrive) is int and 0 <= h.depart < h.arrive for h in job.hops),
                    'invalid retained job or route')
        command = gate['command']
        if transit is not None:
            require(type(transit) is tuple and len(transit) == 4 and road(sim, transit[:2])
                    and transit[0] == agv.cur_node and type(transit[2]) is int and type(transit[3]) is int
                    and 0 <= transit[2] < transit[3], 'invalid retained transit')
            prefix = old_identity['run_id'] + (':' + robot if gate['namespace_routes'] else '')
            require(type(command) is dict and command.get('kind') == 'MOVE'
                    and command.get('nodes') == list(transit[:2]) and command.get('task_id') == agv.cur_task
                    and command.get('revision') == gate['revision']
                    and command.get('route_id') == f"{prefix}:{gate['revision']}"
                    and all(command.get(k) == v for k,v in old_identity.items())
                    and type(command.get('target_xy')) is list and len(command['target_xy']) == 2
                    and all(number(v) for v in command['target_xy'])
                    and number(command.get('speed')) and command['speed'] > 0, 'invalid retained move command')
            for n in transit[:2]:
                expected_nodes[n].add(robot)
            expected_edges[transit[:2]].add(robot)
            expected_edges[transit[:2][::-1]].add(robot)
        else:
            require(command is None, 'stationary gate retains an unsupported command')
            expected_nodes[agv.cur_node].add(robot)
    require(data['reservations']['pinned_nodes'] == expected_nodes
            and data['reservations']['pinned_edges'] == expected_edges, 'physical pins and retained movements differ')


def prepare_restore(sim, data, recorded):
    planner, saved = sim.planner, data['planner']
    require(type(saved) is dict and set(saved) == {'schema','owner','last_expansions'}
            and saved['schema'] == SCHEMA and saved['owner'] == identity(sim)
            and type(saved['last_expansions']) is int and saved['last_expansions'] >= 0,
            'planner schema or definition differs; legacy native payloads are refused')
    require(planner._cached_graph_ptr is None, 'restart requires a fresh native planner graph')
    overlay_guard(vars(sim), planner)
    payload = data['reservations']
    validate_table(sim, payload)
    require_state(sim, data, recorded)
    owner = TABLE(track_shadow=True)
    require(bool(owner._ptr), 'native restart table allocation failed')
    for node, rows in payload['nodes'].items():
        for span, robot in rows:
            owner.reserve_node(node, span, robot)
    for edge, rows in payload['edges'].items():
        for span, robot in rows:
            owner.reserve_edge(*edge, span, robot)
    for robot in sim.executions:
        owner.transfer_pins(robot, [n for n, owners in payload['pinned_nodes'].items() if robot in owners],
                            [e for e, owners in payload['pinned_edges'].items() if robot in owners])
    require(table_data(owner) == payload, 'native restart replay did not preserve shadow rows')
    verify_native_view(sim, owner, payload)
    return owner
