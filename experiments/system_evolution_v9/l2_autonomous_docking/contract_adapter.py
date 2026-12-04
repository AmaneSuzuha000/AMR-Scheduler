"""Receiving side of the synthetic plant. Controller output carries no completion authority."""
from copy import deepcopy
from hashlib import sha256
from math import atan2, cos, dist, hypot, sin
from pathlib import Path
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from tools.wheelset_scene.actuated_cell import InspectionCycle, JointSample
from tools.wheelset_scene.navigation_dock import localized_dock_valid, stamp
from tools.wheelset_scene.navigation_handling import DockedBinObserver
from experiments.dual_track_v8.system_3layer_integration.contracts import (
    Claim, MotionGrant, MotionReceipt, RouteRequest, TaskRelease,
)

RECEIVER = dict(scene_id='track-c-f2', frame_id='map', time_base='ros_sim')
SAMPLE_FIELDS = 63


def header(tick):
    return dict(stamp=dict(sec=tick//20, nanosec=tick%20*50_000_000), frame_id='world')


def vector(x=0., y=0., z=0.):
    return dict(x=x, y=y, z=z)


def entity(name, tick, pose, linear, angular):
    x, y, z, yaw = pose
    return dict(success=True, header=header(tick), state=dict(
        name=name, pose=dict(position=vector(x, y, z),
                             orientation=dict(x=0., y=0., z=sin(yaw/2), w=cos(yaw/2))),
        twist=dict(linear=linear, angular=angular)))


def motion_grant(move, vehicle, released, admitted, margin, generation):
    task = TaskRelease(move, None, ('bogie', 'wheelset', 'brake_valve')[vehicle], 'background',
                       'approach_zone', 'receiving_bay', released, released+75, (10, 5, 1)[vehicle])
    request = RouteRequest(task, vehicle, vehicle, 'refuge', admitted, (3, 2, 1)[vehicle])
    nominal = admitted+11
    return MotionGrant(request, generation, admitted, nominal, margin,
                       Claim(task.origin, admitted, nominal+margin),
                       Claim(task.destination, nominal, released+92))


def motion_receipt(grant, tick, sample_age, certified=False):
    ack = max(grant.nominal_handoff_s, (int(tick)+19)//20)
    status = 'overrun' if ack>grant.nominal_handoff_s+grant.margin_s else 'clear' if certified else 'hold'
    return MotionReceipt(grant, grant.generation, sample_age, status, ack)


def receipt_fields(receipt):
    return {name: getattr(receipt, name) for name in ('generation', 'sample_age_s', 'status', 'ack_s')}


def docking_bundle(raw, grant, operation):
    tick, _, _, _, _, _, attempt = map(int, raw[:7])
    epoch = 20*grant.request.task.released_s
    tick += epoch
    capture = int(raw[21])+epoch
    loc_x, loc_y, loc_yaw, tool = raw[22:26]
    x, y, yaw, vx, vy, omega = raw[56:62]
    speed = hypot(vx, vy)
    robot = f'carrier-{grant.request.robot}'
    base = dict(**RECEIVER, run_id='track-c-experiment', robot_id=robot,
                task_id=f'move-{grant.request.task.move}', route_id=f'route-{grant.generation}')
    command = dict(**base, source='localized', revision=grant.generation, target_xy=[0., 0.])
    reply = entity(robot, tick-1, (x, y, 0., yaw), vector(vx, vy), vector(z=omega))
    # Derive the receiving observation from the state reply's world-frame measurement.
    q = reply['state']['pose']['orientation']
    sensed_yaw = atan2(2*q['w']*q['z'], 1-2*q['z']**2)
    observation = dict(pose=[x, y, sensed_yaw], sim_time_s=stamp(reply),
                       linear_speed=speed, angular_speed=abs(omega))
    proof = dict(feedback=dict(**base, source='localized', event='ARRIVED', seq=attempt,
                               pose=[loc_x, loc_y, loc_yaw], timestamp=capture/20),
                 feedback_result=dict(accepted=True, state='arrived'),
                 guard=dict(header=header(tick-1), guard_id='plant-stop-guard', state='latched',
                            stopped=True, run_id=command['run_id'], route_id=command['route_id'],
                            revision=grant.generation, output_vx=0., output_wz=0.,
                            actual_speed=speed, actual_wz=omega),
                 state_query=dict(service='/wheelset_review/get_entity_state', query_id=attempt,
                                  request=dict(name=robot, reference_frame='world')),
                 state_reply=reply)
    handling = dict(**base, source='gazebo_scout_bin_contact', operation=operation,
                    node_id='receiving_bay', target_xy=command['target_xy'], issued_at=grant.issued_s)
    mass = (270., 125., 25.)[grant.request.class_index]
    support = f'{robot}::handling_deck::support' if operation=='LOAD' else 'receiving_bay::support'
    cargo = command['task_id']+'-cargo'
    profile = dict(scene_id=base['scene_id'], source=handling['source'], robots=[robot],
                   world_to_map=dict(translation_m=[0., 0., 0.], yaw_rad=0.), freshness_s=.15,
                   stable_support_s=.19, dock_position_tolerance_m=.10, dock_yaw_tolerance_rad=.05,
                   cargo_position_tolerance_m=.035, geometry=dict(carrier_frame='handling_deck',
                       bin_mass_kg=mass, loaded_bin_local_m=[.16, 0., .42]),
                   tasks={command['task_id']: dict(cargo_entity=cargo, cargo_collision=cargo+'::body',
                       stations={operation: dict(node_id=handling['node_id'], target_xy=command['target_xy'],
                                                yaw_rad=0., bin_world_xyz=[.16, 0., .42],
                                                support_collision='receiving_bay::support')})})
    samples = []
    deck = robot+'::handling_deck'
    for index, age in enumerate((5, 3, 1)):
        t = tick-age
        start = 26+12*index
        stroke, stroke_rate, offset, cargo_rate, force, fault, x, y, yaw, vx, vy, omega = raw[start:start+12]
        expected = (x+.16*cos(yaw), y+.16*sin(yaw), .42) if operation=='LOAD' else (.16, 0., .42)
        samples.append(dict(source_now=t/20+.025,
            carrier=dict(request=dict(name=deck, reference_frame='world'),
                         reply=entity(deck, t, (x, y, 0., yaw), vector(vx, vy), vector(z=omega))),
            cargo=dict(request=dict(name=cargo, reference_frame='world'), reply=entity(
                cargo, t, (expected[0]+offset, expected[1], expected[2], 0.), vector(cargo_rate), vector())),
            contact=dict(header=header(t), _topic=f'/scout_bin/{command["task_id"]}/bin_contacts',
                         states=[dict(collision1_name=cargo+'::body', collision2_name=support,
                                      info=f'time: [{t/20:.2f}]', contact_normals=[vector(z=1.)],
                                      total_wrench=dict(force=vector(z=force*mass*9.81)))]),
            actuator=dict(header=header(t), _topic=f'/scout_bin/{robot}/joint_states',
                          name=['bin_transfer_stroke', robot+'_servo_fault', robot+'_servo_sequence'],
                          position=[stroke, fault, int(tool)], velocity=[stroke_rate, 0., 0.],
                          _retraction_sequence=int(tool))))
    return dict(command=command, observation=observation, proof=proof, now=tick/20,
                handling=handling, profile=profile, samples=samples)


def adjudicate(bundle):
    """Return receiver status, original dock decision, and handling evidence digest."""
    c, obs, p, now = (bundle[k] for k in ('command', 'observation', 'proof', 'now'))
    original = localized_dock_valid(c, obs, p, 'track-c-experiment', now)
    if not original:
        return False, 'localized_dock_valid', None
    if (dist(obs['pose'][:2], c['target_xy'])>.10 or abs(obs['pose'][2])>.05 or
            obs['linear_speed']>=.01 or obs['angular_speed']>=.02):
        return True, 'measured_alignment_or_stop', None
    evidence = {}

    def receive(hash_id, data):
        if sha256(data).hexdigest()!=hash_id:
            raise ValueError('handling evidence digest differs from receiver bytes')
        evidence[hash_id] = data

    observer = DockedBinObserver(bundle['profile'], receive)
    handling = None
    if not 0 <= now-stamp(bundle['samples'][-1]['contact']) <= .15:
        return True, 'stale_handling', None
    for sample in bundle['samples']:
        message = observer.observe(bundle['handling'], **sample)
        if message is not None:
            handling = message
    if (handling is None or handling['evidence_id'] not in evidence or
            handling['event']!='HANDLING_COMPLETED' or handling['task_id']!=c['task_id'] or
            handling['run_id']!=c['run_id'] or handling['route_id']!=c['route_id'] or
            not handling['stopped']):
        return True, 'handling_evidence', None
    return True, 'accepted', handling['evidence_id']


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def check_actuated_cell():
    cycle = InspectionCycle()
    update = lambda t, x, v=0., probe=0.: cycle.update(JointSample(t, x, v, probe, 0., 0., 0.))
    update(0, 0.); update(1, 11., .2)
    require(cycle.state=='transfer', 'moving fixture advanced inspection')
    update(2, 11.); update(3, 11., probe=.22)
    require(cycle.state=='rotate', 'measured fixture did not advance inspection')
    update(16, 11., probe=.22)
    require(cycle.state=='failed' and cycle.fault=='rotate_timeout' and cycle.station=='derust',
            'inspection fault failed to retain station')
    return dict(moving_fixture_blocks=True, measured_response_advances=True, fault_latches_station=True)


def receiver_falsifiers():
    raw = [0.]*SAMPLE_FIELDS
    raw[0], raw[6], raw[21], raw[25] = 300, 1, 298, 1
    for i in range(3):
        raw[30+12*i] = 1.
    valid = docking_bundle(raw, motion_grant(400000, 0, 0, 0, 10, 400000), 'UNLOAD')
    require(adjudicate(valid)[1]=='accepted', 'known valid receiving fixture failed')
    out = {}
    for kind in ('wrong_route', 'stale_state', 'stale_feedback', 'moving_guard', 'localized_misalignment',
                 'actual_misalignment', 'actual_yaw', 'moving_vehicle', 'handling_fault',
                 'wrong_support', 'unretracted_finger', 'stale_handling'):
        b = deepcopy(valid)
        proof, obs = b['proof'], b['observation']
        if kind=='wrong_route': proof['feedback']['route_id'] = 'old-route'
        elif kind=='stale_feedback': proof['feedback']['timestamp'] -= .20
        elif kind=='moving_guard': proof['guard']['actual_speed'] = .02
        elif kind=='localized_misalignment': proof['feedback']['pose'][0] = .112
        elif kind=='stale_state':
            proof['state_reply']['header'] = header(295)
            obs['sim_time_s'] = stamp(proof['state_reply'])
        elif kind=='actual_misalignment':
            proof['state_reply']['state']['pose']['position']['x'] = obs['pose'][0] = .112
        elif kind=='actual_yaw':
            proof['state_reply']['state']['pose']['orientation'].update(w=cos(.031), z=sin(.031))
            obs['pose'][2] = .062
        elif kind=='moving_vehicle':
            proof['state_reply']['state']['twist']['linear']['x'] = obs['linear_speed'] = .02
        elif kind=='handling_fault': b['samples'][1]['actuator']['position'][1] = 1.
        elif kind=='wrong_support': b['samples'][1]['contact']['states'][0]['collision2_name'] = 'wrong-support'
        elif kind=='unretracted_finger': b['samples'][1]['actuator']['position'][0] = .02
        elif kind=='stale_handling': b['samples'][-1]['contact']['header'] = header(295)
        exact, status, _ = adjudicate(b)
        require(status!='accepted', f'faulty fixture passed: {kind}')
        if kind in ('wrong_route', 'stale_state', 'stale_feedback', 'moving_guard', 'localized_misalignment'):
            require(not exact, f'wheelset validator accepted its direct falsifier: {kind}')
        else:
            require(exact, f'falsifier did not reach the strict receiving gate: {kind}')
        out[kind] = dict(rejected_by=status, localized_dock_valid=exact)
    return out
