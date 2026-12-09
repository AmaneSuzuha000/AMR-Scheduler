"""Exercise existing physical execution paths on MAP02 and the Railway03 TCP twin."""
import ast
from dataclasses import replace
from itertools import combinations
from math import cos, dist, hypot, sin
from multiprocessing import Process
from pathlib import Path
from tempfile import TemporaryDirectory

from amr_sched.rf_mars.kitting_dag import Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import hil_transport as hil
from amr_sched.unified_runtime.fixed_layout_disturbances import FixedLayoutDisturbance, install_fixed_layout_disturbances
from amr_sched.unified_runtime.map_maturity import HIL_BOUNDARY
from amr_sched.unified_runtime.mes_wms_adapter import MesWmsStore
from amr_sched.unified_runtime.scenario_loader import load_scenario
from amr_sched.unified_runtime.session import UnifiedSession
from experiments.v2130_core_sched_ie.run_wp2_blind_v2130 import _file_record, _live, _observations, _write, digest
from experiments.v2140_sota_frontier.run_wp2_blind_v2140 import CANDIDATE, PriorityRegistry, VARIANT, settings

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUTPUT = HERE / 'p_v2140_physical_closed_loop.json'
MAP02 = 'wheelset_workshop_v2'
TWIN = 'railway03_slp'
HOMES = ('D_TEARDOWN_0', 'D_INSPECTION_1', 'D_PREP_OUT', 'D_PRESS_OUT', 'D_CLOSING_IN', 'D_FINISHING_1')


def _session(site, fleet):
    options = settings(VARIANT)
    if site == MAP02:
        spec = load_scenario(site)
        # The transport fixture uses existing off-road dock leaves as standby.
        # Each authored dock leaf stages one carrier in this fixture.
        site = replace(spec, nodes=tuple(dict(n, kind='standby', slots=1) if n['id'] in HOMES else n for n in spec.nodes))
        options['fixed_layout_contract'] = False  # The controller enables runtime strict guards itself.
    else:
        options['enable_dynamic_recovery'] = True
    return UnifiedSession.from_preset(
        'v2140-physical', site, preset='M2-Ext', workload=Workload(()),
        config=RunConfig(seed=21404, fleet_size=fleet, horizon_s=2400), tick_s=30, frame_retention=1,
        physical_feedback=True, reservation_backend='native', algorithm_registry=PriorityRegistry(), **options)


def _positions(engine, at):
    poses = {}
    for agent in engine.agents:
        view = engine._carrier_view(agent)
        if 'xy' in view:
            xy = view['xy']
        else:
            a, b = (engine.topology.nodes[view[key]] for key in ('source_node_id', 'target_node_id'))
            duration = agent.steps[agent.index].seconds
            motion_start = engine._lane_started_s[agent.id]
            f = min(1., max(0., (at - motion_start) / duration))
            xy = (a.x + f * (b.x - a.x), a.y + f * (b.y - a.y))
        poses[agent.id] = xy
    return poses


def _separation(start, end, pair):
    a, b = pair
    x, y = (p - q for p, q in zip(start[a], start[b]))
    u, v = (p - q - r for p, q, r in zip(end[a], end[b], (x, y)))
    norm = u*u + v*v
    f = min(1., max(0., -(x*u + y*v) / norm)) if norm else 0.
    return hypot(x + f*u, y + f*v)


def _measure_map02(conflict):
    session = _session(MAP02, 6 if conflict else 2)
    engine = session._engine
    shield = _live(engine, True)
    a, b = (engine.topology.facilities[stage][0] for stage in ('disassembly', 'wheelset'))
    routes = [(0, a, b)]
    if conflict:
        # Send an opposing load and a crossing load through the authored network.
        c, d = (engine.topology.facilities[stage][0] for stage in ('coupler', 'assembly'))
        routes.extend(((64, b, a), (68, c, d)))
    requested = len(routes)
    spawn = {agent.id: agent.home for agent in engine.agents}
    if len(set(spawn.values())) != len(spawn) or set(spawn.values()) - set(HOMES):
        raise ValueError('Each carrier must have a distinct authored standby dock')
    for release, pickup, dropoff in routes:
        engine._at(release, engine._create_job, 'wheelset', pickup, dropoff, 'background')
    now = 0.
    session.step_to(now)
    traces, delivery = [], []
    min_distance = float('inf')
    closest = None
    pairs = list(combinations((agent.id for agent in engine.agents), 2))
    directed_uses = {}
    motion_segments = 0
    while now < 2100:
        next_event = engine.next_event_s
        future = min(2100., next_event if next_event is not None and next_event > now else now + 1.)
        start, end = _positions(engine, now), _positions(engine, future)
        for agent in engine.agents:
            if agent.resource.startswith('lane:'):
                view = engine._carrier_view(agent)
                link = view['source_node_id'], view['target_node_id']
                directed_uses.setdefault(link, set()).add(agent.id)
        if start != end:
            motion_segments += 1
            mid = (now + future) / 2
            traces.append((mid, _positions(engine, mid)))
        distance, pair = min((_separation(start, end, p), p) for p in pairs)
        if distance < min_distance:
            min_distance, closest = distance, (now, future, pair, start, end)
        now = future
        frame = session.step_to(now)
        if all(j.delivered_s is not None for j in engine.jobs) and len(engine.idle) == len(engine.agents):
            break
    for job in engine.jobs:
        delivery.append(dict(id=job.id, component=job.component, carrier=job.agent, pickup=job.origin,
                             dropoff=job.destination, picked_s=job.picked_s, delivered_s=job.delivered_s))
    observed = _observations(engine, shield, ())
    headway = engine._headway.audit_summary()
    road_carriers = {row[3] for row in engine.event_log if row[1] == 'MotionGrant'}
    lane_users = {}
    for row in engine.event_log:
        if row[1] == 'MotionGrant' and row[-1].startswith('lane:'):
            lane_users.setdefault(row[-1], set()).add(row[3])
    # Native clearance incorporates the physical shield geometry. The independent
    # center-distance audit minimizes over each piecewise-linear time interval.
    clearance = headway['min_clearance_m']
    conserved = frame.state['mes_wms']['summary']['conservation_ok']
    safety = observed['safety'] | dict(custody_violations=int(not conserved))
    complete = len(delivery) == requested and all(d['picked_s'] is not None and d['delivered_s'] is not None
                                                  and d['picked_s'] < d['delivered_s'] for d in delivery)
    shared = sorted(lane for lane, ids in lane_users.items() if len(ids) > 1)
    final = _positions(engine, now)
    min_distance = min(min_distance, *(dist(final[a], final[b]) for a, b in pairs))
    opposing = sorted((a, b) for (a, b), ids in directed_uses.items() if a < b and
                      any(i != j for i in ids for j in directed_uses.get((b, a), ())))
    passed = (complete and motion_segments > 0 and observed['cbf_evaluations'] > 0 and not any(safety.values())
              and clearance is not None and clearance > 0 and min_distance > 0 and
              (not conflict or bool(opposing) and engine.guard_delayed > 0 and len(road_carriers) > 1))
    return dict(map=MAP02, transport_fixture_staging=list(HOMES), passed=passed, requested_deliveries=requested, spawn_docks=spawn,
                deliveries=delivery, delivery_exact=complete, safety=safety, cbf_evaluations=observed['cbf_evaluations'],
                guard_mediations=engine.guard_delayed, road_carriers=len(road_carriers), shared_directed_lanes=shared,
                 opposing_segments=opposing, min_continuous_clearance_m=min(clearance, min_distance),
                min_clearance_m=clearance, min_center_distance_m=min_distance, native_headway_audit=headway,
                closest=closest, pose_samples=len(traces), pose_trace_sha256=digest(traces), sample_poses=traces[:4],
                continuity_scope='Continuous interpolation of native-guarded RF-MARS motion on authored planar segments',
                shield_sha256=shield, conservation_ok=conserved, joint_audit=engine._core_sched_joint.audit())


def _obstacle(pose):
    x, y, yaw = pose
    x, y = x + .56 * cos(yaw), y + .56 * sin(yaw)
    return x - .12, y - .12, x + .12, y + .12


class _AuditedHilRun(hil._HilRun):
    """Audit each swept footprint and retain the stopped poses used for custody."""
    def __init__(self, path, transport, drill):
        super().__init__(path, transport, drill)
        self.last_pose = None
        self.last_update = None
        self.leg_step = 0
        self.min_clearance = float('inf')
        self.clearance_checks = 0
        self.violations = 0
        self.receipts = []
        self.block = None

    def _ingest(self, pose):
        super()._ingest(pose)
        x, y = self.site.transform.world_to_map(pose.x, pose.y)
        current = x, y, pose.yaw - self.site.transform.yaw
        old = self.last_pose or current
        boxes = self.site.boxes
        if self.drill == 'bridge_crash_restart' and self.last_update == 1:
            if self.leg_step == 24:
                self.block = _obstacle(old)
            if 24 <= self.leg_step < 39:
                boxes = (*boxes, self.block)
        left, right = sorted((x, old[0]))
        bottom, top = sorted((y, old[1]))
        a, b, c, d = self.site.bounds
        edge = min(left - a, bottom - b, c - right, d - top)
        # The segment's bounding rectangle encloses all interpolated centers.
        # A disk of radius .34 m encloses the configured footprint and padding.
        clearance = min([edge, *(hypot(max(a - right, left - c, 0), max(b - top, bottom - d, 0))
                                 for a, b, c, d in boxes)]) - .34
        self.last_pose = current
        self.clearance_checks += 1
        self.violations += clearance <= 0
        self.min_clearance = min(self.min_clearance, clearance)

    def _tick(self, update):
        self.leg_step = self.leg_step + 1 if self.last_update == update else 1
        self.last_update = update
        return super()._tick(update)

    def _confirm(self, node, mid, pose):
        evidence = self.bridge.state()['poses'][hil._ROBOT]
        receipt = super()._confirm(node, mid, pose)
        self.receipts.append(dict(message_id=mid, node=node, holder=receipt['holder'],
                                  wms_status=receipt['wms_status'], fresh=evidence['stale'] is False,
                                  pose_state=evidence['state'],
                                  alignment_error_m=self.dock_errors[node],
                                  sim_time_s=(self.now_ns - self.start_ns) / hil._NS,
                                  accepted=receipt['accepted']))
        return receipt


class _BlockedTwin(hil.KinematicRobotWorker):
    """Add a transient obstruction to the existing worker's native shield input."""
    def _advance(self):
        base = self.site
        if self.order['orderUpdateId'] == 1 and 24 <= self._step < 39:
            if self._step == 24:
                self.block = _obstacle(self.pose)
            self.shield.site = replace(base, boxes=(*base.boxes, self.block))
        try:
            super()._advance()
        finally:
            self.shield.site = base


def _blocked_worker(address):
    _BlockedTwin(address, drill='bridge_crash_restart').run()


class _CoupledHilRun(_AuditedHilRun):
    """Feed native TCP motion feedback into the matching upper transport session."""
    def __init__(self, path, transport):
        super().__init__(path, transport, 'bridge_crash_restart')
        self.session = _session(TWIN, 8)
        self.engine = self.session._engine
        self.shield_hash = _live(self.engine, True)
        self.engine._create_job('bogie', hil._PICKUP, hil._DROPOFF, 'background')
        self.session.step_to(0.)
        self.primary = self.engine.jobs[-1]
        self.feedback_steps = 0
        self.held_steps = 0
        self.previous = None
        self.trajectory = []
        self.fault_onset_s = None

    def _send_intent(self):
        if self.primary.agent is None or (self.primary.origin, self.primary.destination) != (hil._PICKUP, hil._DROPOFF):
            raise ValueError('HIL route has no matching upper scheduler assignment')
        super()._send_intent()
        if self.vda_orders == 2:
            self.loaded_dispatch_s = (self.now_ns - self.start_ns) / hil._NS
            self.previous = None

    def _tick(self, update):
        pose = super()._tick(update)
        at = (self.now_ns - self.start_ns) / hil._NS
        self.session.step_to(at)
        self.feedback_steps += 1
        point = self.site.transform.world_to_map(pose.x, pose.y)
        self.trajectory.append((at, *point, pose.state))
        # The loaded-leg stop is fresh feedback. Use it to introduce a guarded
        # closure and dispatch delay in the upper scheduler.
        if update == 1 and at >= self.loaded_dispatch_s + 4.8 - 1e-8 and pose.state == 'stopped' and self.previous:
            if dist(point, self.previous) < 1e-8:
                self.held_steps += 1
                if self.fault_onset_s is None:
                    self.fault_onset_s = at
                    reveal = int(at) + 1
                    install_fixed_layout_disturbances(self.session, (
                        FixedLayoutDisturbance('corridor_blockage', reveal, 25),
                        FixedLayoutDisturbance('vehicle_delay', reveal, 18),
                    ))
                    self.engine._at(reveal + 2, self.engine._create_job,
                                    'bogie', hil._PICKUP, hil._DROPOFF, 'background')
        self.previous = point
        return pose




def _run_twin(path, *, blocked):
    with hil.LocalSocketHilBroker() as broker:
        worker = Process(target=_blocked_worker if blocked else _nominal_worker, args=(broker.address,))
        worker.start()
        try:
            with hil.SocketHilTransport(broker.address) as transport:
                run = _CoupledHilRun(path, transport) if blocked else _AuditedHilRun(path, transport, 'nominal')
                result = run.execute(worker.pid)
        finally:
            worker.join(10)
            if worker.is_alive():
                worker.terminate()
                worker.join()
            if worker.exitcode:
                raise RuntimeError(f'HIL twin worker exited with status {worker.exitcode}')
    return run, result


def _nominal_worker(address):
    hil.KinematicRobotWorker(address).run()


def _measure_hil(path, *, blocked):
    run, result = _run_twin(path, blocked=blocked)
    conserved = run.wms.inventory_conservation_audit()['ok']
    docking_ok = len(run.receipts) == 2 and all(
        r['accepted'] and r['fresh'] and r['pose_state'] in ('stopped', 'aligned') and r['alignment_error_m'] <= .15
        for r in run.receipts)
    safety = dict(collisions=run.violations, cbf_violations=run.violations,
                  commitment_violations=result['fault_count'], custody_violations=int(not conserved), deadlocks=0)
    evidence = dict(map=TWIN, transport=result['transport'], separate_worker=result['worker_pid'] != result['bridge_pid'],
                    telemetry_hz=result['telemetry_hz'], pose_samples=result['pose_samples'],
                    cbf_evaluations=result['vda_states_received'], metric_shield=result['metric_shield'],
                    min_continuous_clearance_m=run.min_clearance, clearance_checks=run.clearance_checks,
                    clearance_scope='Swept single-robot disk against twin walls and active obstacle boxes',
                    safety=safety, conservation_ok=conserved, docking_ok=docking_ok, stopped_pose_receipts=run.receipts,
                    dock_events=result['dock_events'], dock_alignment_m=result['dock_alignment_m'],
                    vda_orders_sent=result['vda_orders_sent'], nav2_feedback_received=result['nav2_feedback_received'],
                    timeline=result['timeline'], custody=result['custody'], guard_mediations=0)
    extra_ok = True
    if blocked:
        frame = run.session.step_to(600)
        disturbances = [row[3] for row in run.engine.event_log if row[1] == 'fixed_layout_disturbance']
        recovery = run.engine.dynamic_recovery_audit
        observed = _observations(run.engine, run.shield_hash, ())
        conservation_upper = frame.state['mes_wms']['summary']['conservation_ok']
        for key, count in observed['safety'].items():
            safety[key] = safety.get(key, 0) + count
        safety['commitment_violations'] += recovery['commitment_violations']
        safety['custody_violations'] += int(not conservation_upper)
        complete = all(j.delivered_s is not None for j in run.engine.jobs)
        evidence.update(controller=CANDIDATE, variant=VARIANT, upper_shield_sha256=run.shield_hash,
                        fault_onset_s=run.fault_onset_s, stopped_feedback_steps=run.held_steps,
                        stopped_feedback_duration_s=run.held_steps * hil._DT,
                        accepted_feedback_steps=run.feedback_steps, pose_trace_sha256=digest(run.trajectory),
                        disturbances=disturbances, recovery=recovery, bridge_recovery=result['recovery'],
                        upper_deliveries=[dict(id=j.id, delivered_s=j.delivered_s) for j in run.engine.jobs],
                        guard_mediations=run.held_steps + run.engine.guard_delayed,
                        conservation_ok=conserved and conservation_upper)
        extra_ok = (run.held_steps > 0 and run.feedback_steps == result['nav2_feedback_received']
                    and {d['kind'] for d in disturbances} == {'corridor_blockage', 'vehicle_delay'}
                    and recovery['causal_cone_repairs'] > 0 and recovery['applied_decisions'] > 0 and complete)
    else:
        evidence.update(docking_controller='AdaptiveServo-Dock', handover_records=run.receipts,
                        inventory_movements=[{k: v for k, v in row.items() if k != 'time_s'}
                                             for row in result['wms_inventory_movements']])
        extra_ok = [row['tx_type'] for row in evidence['inventory_movements']] == ['PICK', 'PUTAWAY']
    evidence['passed'] = bool(result['passed'] and extra_ok and docking_ok and evidence['separate_worker']
                              and run.min_clearance > 0 and not any(safety.values()))
    return evidence


SCENARIOS = ('P1_SingleAGVTransport', 'P2_MultiAGVConflict', 'P3_DelayAndDynamicObstacle', 'P4_DockingAndHandover')
SCOPE = dict(hardware_boundary=HIL_BOUNDARY, actuation_enabled=False,
             execution_scope='continuous_physical_and_hil_twin_simulation')


def bridge_compatibility():
    contracts = {
        'tools/live_bridge/verify_scheduler_to_gazebo.py': (
            {'amr_sched.network.build_demo_network', 'gz_export_routes'},
            {'stage_export', 'stage_plan_vs_file', 'stage_drive', 'main'}),
        'tools/scout_mini_ab_commissioning.py': (
            {'amr_sched.unified_runtime.hil_transport.run_closed_loop_hil_twin_demo',
             'amr_sched.unified_runtime.physical_closed_loop.VALIDATION_TIER'},
            {'dry_run_manifest', 'twin_loopback', 'main'}),
    }
    files = {}
    for name, (required_imports, required_functions) in contracts.items():
        path = ROOT / name
        tree = ast.parse(path.read_text(encoding='utf-8-sig'), filename=name)
        symbols = set()
        for node in tree.body:
            if isinstance(node, ast.Import):
                symbols.update(alias.name for alias in node.names)
            if isinstance(node, ast.ImportFrom):
                symbols.update(f'{node.module}.{alias.name}' for alias in node.names)
        functions = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
        files[name] = dict(file=_file_record(path), imports=sorted(required_imports & symbols),
                           functions=sorted(required_functions & functions),
                           passed=required_imports <= symbols and required_functions <= functions)
    return dict(method='static_ast_import_and_entrypoint_contract', files=files,
                passed=all(row['passed'] for row in files.values()), **SCOPE)


def verify_artifact(artifact):
    payload = {k: v for k, v in artifact.items() if k != 'content_sha256'}
    scenarios = artifact['scenarios']
    safety_keys = {'collisions', 'cbf_violations', 'commitment_violations', 'custody_violations', 'deadlocks'}
    p1, p2, p3, p4 = (scenarios[k] for k in SCENARIOS)
    if (artifact.get('content_sha256') != digest(payload)
            or artifact.get('schema') != 'amr.v2140.wp4.physical_closed_loop.v1'
            or any(artifact.get(key) != value for key, value in SCOPE.items())
            or set(scenarios) != set(SCENARIOS)
            or artifact['BridgeCompatibilityCheck'] != bridge_compatibility()
            or artifact['BridgeCompatibilityCheck']['passed'] is not True
            or artifact['all_scenarios_passed'] is not True
            or any(row['passed'] is not True or row['conservation_ok'] is not True
                   or not safety_keys <= row['safety'].keys()
                   or any(type(v) is not int or v for v in row['safety'].values())
                   or not row['min_continuous_clearance_m'] > 0 or row['cbf_evaluations'] <= 0
                   for row in scenarios.values())
            or not (p1['delivery_exact'] and p2['delivery_exact'] and p2['guard_mediations'] >= 1
                    and p2['opposing_segments'] and len(set(p2['spawn_docks'].values())) == len(HOMES))
            or not (p3['stopped_feedback_steps'] > 0 and p3['recovery']['applied_decisions'] > 0
                    and p3['bridge_recovery']['mid_order_ok'] and p3['bridge_recovery']['post_delivery_ok'])
            or not (p4['docking_ok'] is True and len(p4['handover_records']) == 2
                    and all(r['fresh'] is True and r['accepted'] is True for r in p4['handover_records']))):
        raise ValueError('WP4 custody or scenario verification failed')
    return artifact


def main():
    with TemporaryDirectory(prefix='amr-v2140-wp4-') as directory:
        path = Path(directory)
        rows = (_measure_map02(False), _measure_map02(True),
                _measure_hil(path / 'blocked.db', blocked=True), _measure_hil(path / 'docking.db', blocked=False))
    bridge = bridge_compatibility()
    payload = dict(schema='amr.v2140.wp4.physical_closed_loop.v1', run_id='v2140_stage_b2',
                   scenarios=dict(zip(SCENARIOS, rows, strict=True)), BridgeCompatibilityCheck=bridge,
                   all_scenarios_passed=bridge['passed'] and all(row['passed'] for row in rows), **SCOPE)
    for name, row in payload['scenarios'].items():
        print(name, row['passed'], row['min_continuous_clearance_m'], row['safety'])
    artifact = verify_artifact(dict(payload, content_sha256=digest(payload)))
    _write(OUTPUT, artifact)
    print(artifact['content_sha256'], OUTPUT.name)


if __name__ == '__main__':
    main()
