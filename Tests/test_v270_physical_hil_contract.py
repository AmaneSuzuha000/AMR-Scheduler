"""Seven-stage HIL protocol acceptance; never drives a physical robot."""
from math import pi

import pytest
from fastapi.testclient import TestClient

from amr_sched.unified_runtime.physical_closed_loop import (
    VALIDATION_TIER, CalibratedSE2Transform, PhysicalRobotBridge,
)
from web import server


class Clock:
    time = 100.

    def __call__(self):
        return self.time

    def tick(self, seconds=.1):
        self.time += seconds
        return self.time


def bridge_fixture(*, freshness=2.):
    clock = Clock()
    bridge = PhysicalRobotBridge(
        {'A': (0., 0.), 'B': (2., 0.), 'Z': (0., 2.)},
        [('A', 'B', 'shared', False), ('Z', 'A', 'approach', False)],
        clock=clock, freshness_s=freshness, dock_yaws={'A': 0., 'B': 0.},
    )
    return bridge, clock


def calibrated(*, freshness=2.):
    bridge, clock = bridge_fixture(freshness=freshness)
    bridge.calibrate([(0, 0), (2, 0), (0, 2)], [(10, 20), (10, 22), (8, 20)])
    return bridge, clock


def pose(bridge, clock, x, y, state, robot='R1', yaw=pi/2):
    return bridge.ingest_pose(robot, 10-y, 20+x, yaw, clock.tick(), state)


def start(bridge, clock):
    pose(bridge, clock, 0, 0, 'stopped')
    return bridge.dispatch_a_to_b('R1', 'A', 'B', 'order-1', 'coupler', 'dispatch-1')


def test_calibration_residuals_and_inverse():
    fit = CalibratedSE2Transform.fit([(0, 0), (3, 0)], [(10, 20), (10, 23)])
    assert fit.max_residual_m <= .05
    assert fit.map_to_world(2, 1) == pytest.approx((9, 22))
    assert fit.world_to_map(9, 22) == pytest.approx((2, 1))
    bridge, _ = calibrated()
    old = bridge.state()['calibration']
    with pytest.raises(ValueError, match='residual'):
        bridge.calibrate([(0, 0), (3, 0)], [(10, 20), (10, 24)])
    with pytest.raises(ValueError, match='Degenerate'):
        bridge.calibrate([(0, 0), (0, 0)], [(1, 1), (1, 1)])
    with pytest.raises(ValueError, match='limit'):
        bridge.calibrate([(0, 0), (3, 0)], [(0, 0), (3, 0)], max_residual_m=.051)
    assert bridge.state()['calibration'] == old


def test_full_seven_stage_loop_and_idempotent_custody():
    bridge, clock = calibrated()
    payload = start(bridge, clock)
    assert payload['validation_tier'] == VALIDATION_TIER and not payload['actuation_enabled']
    assert [n['nodeId'] for n in payload['vda5050']['nodes']] == ['A', 'B']
    assert payload['vda5050']['edges'][0]['sequenceId'] == 1
    assert not payload['vda5050']['nodes'][-1]['released'] and not payload['vda5050']['edges'][0]['released']
    assert payload['nav2']['action'] == 'NavigateThroughPoses'
    assert bridge.dispatch_a_to_b('R1', 'A', 'B', 'order-1', 'coupler', 'dispatch-1') == payload
    with pytest.raises(ValueError, match='bound'):
        bridge.dispatch_a_to_b('R1', 'B', 'A', 'order-2', 'coupler', 'dispatch-1')
    status = bridge.state()
    assert status['orders']['order-1']['docking_stage'] == 'APPROACH'
    assert status['reservations'] == {'shared': 'order-1'}
    assert status['corridor_poses']['shared'] == ['R1']
    assert status['custody'] == {} and status['wms_transactions'] == []
    with pytest.raises(ValueError, match='active'):
        bridge.calibrate([(0, 0), (2, 0)], [(0, 0), (2, 0)])
    with pytest.raises(ValueError, match='evidence'):
        bridge.confirm_arrival('order-1', 'R1', 'A', clock(), 'bad-before-pose')
    pose(bridge, clock, 0.16, 0., 'aligned')
    with pytest.raises(ValueError, match='evidence'):
        bridge.confirm_arrival('order-1', 'R1', 'A', clock(), 'outside-tolerance')
    pose(bridge, clock, .14, 0., 'stopped')
    assert bridge.state()['orders']['order-1']['docking_stage'] == 'ALIGN'
    pose(bridge, clock, .05, 0., 'aligned', yaw=pi)
    assert bridge.state()['orders']['order-1']['docking_stage'] == 'ALIGN'
    pose(bridge, clock, .05, 0., 'aligned')
    assert bridge.state()['orders']['order-1']['docking_stage'] == 'HANDOFF_CONFIRM'
    pick = ('order-1', 'R1', 'A', clock(), 'pickup')
    pickup = bridge.confirm_arrival(*pick)
    assert pickup['wms_status'] == 'IN_TRANSIT'
    assert pickup['vda5050']['orderUpdateId'] == 1 and all(n['released'] for n in pickup['vda5050']['nodes'])
    assert pickup['nav2']['phase'] == 'DROPOFF'
    assert bridge.confirm_arrival(*pick)['holder'] == 'robot:R1'
    assert bridge.confirm_arrival(*pick[:-1], 'replay-pickup')['reason'] == 'ALREADY_CONFIRMED'
    assert len(bridge.state()['wms_transactions']) == 1
    assert bridge.state()['orders']['order-1']['docking_stage'] == 'DEPART'
    assert not bridge.ingest_pose('R1', 10., 20., pi/2, clock(), 'moving')['accepted']
    pose(bridge, clock, 1., 0., 'moving')
    pose(bridge, clock, 2., 0., 'aligned')
    drop = ('order-1', 'R1', 'B', clock(), 'dropoff')
    accepted = bridge.confirm_arrival(*drop)
    assert accepted['wms_status'] == 'RECEIVED'
    assert bridge.confirm_arrival(*drop) == accepted
    status = bridge.state()
    assert status['custody'] == {'order-1': 'bay:B'} and status['reservations'] == {}
    assert status['orders']['order-1']['complete'] and len(status['wms_transactions']) == 2
    assert status['inventory_at_bay'] == {'B': {'coupler': 1}}
    assert [ev['stage'] for ev in status['dock_events'] if ev['leg'] == 0][-4:] == [
        'APPROACH', 'ALIGN', 'HANDOFF_CONFIRM', 'DEPART']


def test_shared_corridor_multi_robot_projection_and_hold():
    bridge, clock = calibrated()
    start(bridge, clock)
    pose(bridge, clock, 0, 2, 'stopped', robot='R2')
    with pytest.raises(ValueError, match='reserved'):
        bridge.dispatch_a_to_b('R2', 'Z', 'B', 'order-2', 'coupler', 'dispatch-2')
    pose(bridge, clock, 1, 0, 'moving', robot='R2')
    state = bridge.state()
    assert state['corridor_poses']['shared'] == ['R1', 'R2']
    assert state['orders']['order-1']['hold_reason'] == 'CORRIDOR_OCCUPANCY_MISMATCH'
    assert state['reservations']['shared'] == 'order-1' and state['custody'] == {}


def test_comms_timeout_after_pickup_preserves_custody():
    bridge, clock = calibrated()
    start(bridge, clock)
    pose(bridge, clock, 0, 0, 'aligned')
    bridge.confirm_arrival('order-1', 'R1', 'A', clock(), 'pickup')
    clock.tick(2.01)
    pose(bridge, clock, 2, 0, 'aligned')  # A late refresh must not clear timeout.
    status = bridge.state()
    assert status['orders']['order-1']['hold_reason'] == 'COMMS_TIMEOUT'
    assert status['orders']['order-1']['recovery'] == 'PRESERVE_CUSTODY_AND_LEASES'
    with pytest.raises(ValueError, match='evidence'):
        bridge.confirm_arrival('order-1', 'R1', 'B', clock(), 'dropoff')
    assert status['custody'] == {'order-1': 'robot:R1'} and status['reservations'] == {'shared': 'order-1'}
    assert len(bridge.state()['wms_transactions']) == 1


@pytest.mark.parametrize('kind', ['pose', 'eta'])
def test_drift_monitor_safe_hold(kind):
    bridge, clock = calibrated(freshness=30.)
    start(bridge, clock)
    if kind == 'pose':
        pose(bridge, clock, .6, .6, 'moving')
    else:
        clock.tick(16.)
    order = bridge.state()['orders']['order-1']
    assert order['hold_reason'] == 'EXECUTION_DRIFT'
    assert order['recovery'] == 'REQUIRE_STOP_PROOF_BEFORE_REPLAN'
    assert (order['pose_error_m'] > .5) if kind == 'pose' else (order['eta_drift_s'] > 15.)


def test_rest_hil_contract_is_separate_and_never_actuates(monkeypatch):
    bridge, clock = bridge_fixture()
    monkeypatch.setattr(server, '_physical_hil', lambda: bridge)
    with TestClient(server.app) as api:
        prefix = '/api/physical'
        assert api.get(prefix+'/state').json()['calibration'] is None
        result = api.post(prefix+'/calibrate', json={'map_points': [(0, 0), (2, 0)], 'world_points': [(0, 0), (2, 0)]})
        assert result.status_code == 200, result.text
        assert result.json()['max_residual_m'] <= .05
        def post_pose(x, state):
            return api.post(prefix+'/pose', json=dict(robot_id='a', x=x, y=0., yaw=0., ts_monotonic=clock.tick(), state=state))
        assert post_pose(0., 'stopped').status_code == 200
        body = dict(robot_id='a', pickup_node='A', dropoff_node='B', order_id='o', message_id='d')
        response = api.post(prefix+'/dispatch_a_to_b', json=body)
        assert response.status_code == 200, response.text
        assert api.post(prefix+'/dispatch_a_to_b', json=body).json() == response.json()
        assert not response.json()['actuation_enabled']
        assert post_pose(0., 'aligned').status_code == 200
        arrive = dict(order_id='o', robot_id='a', node_id='A', ts_monotonic=clock(), message_id='p')
        assert api.post(prefix+'/confirm_arrival', json=arrive).json()['accepted']
        status = api.get(prefix+'/state').json()
        assert status['validation_tier'] == VALIDATION_TIER and not status['actuation_enabled']
        assert status['custody'] == {'o': 'robot:a'}
