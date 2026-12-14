"""Regression coverage for the causal bottleneck predictor and opt-in admission hook."""

from types import SimpleNamespace

from amr_sched.algorithms.core_sched_joint import CoReSchedJointConfig, CoReSchedJointController
from amr_sched.unified_runtime.bottleneck_predictor import CausalBottleneckPredictor


def _station(time_s, state='productive', **extra):
    return {
        'resource': 'assembly:A', 'stage': 'assembly', 'bay': 'A', 'state': state,
        'active_work_s': extra.get('active_work_s', 900), 'queue_work_s': extra.get('queue_work_s', 0),
        'inbound_work_s': extra.get('inbound_work_s', 0), 'queue_depth': extra.get('queue_depth', 0),
        'upstream_wip': extra.get('upstream_wip', 0), 'capacity': 1,
        'outage_remaining_s': extra.get('outage_remaining_s', 0), 'material_holds': 0,
    }


def test_truncated_tape_prefix_is_bit_identical_and_future_fields_are_ignored():
    left = CausalBottleneckPredictor()
    right = CausalBottleneckPredictor()
    prefix = {'observed_at_s': 0, 'stations': [_station(0)], 'corridors': []}
    left.update_observation(prefix)
    right.update_observation(prefix)
    left.update_observation({'observed_at_s': 120, 'stations': [_station(120)], 'corridors': [],
                             'future_outage': 'not-visible'})
    right.update_observation({'observed_at_s': 120, 'stations': [_station(120)], 'corridors': [],
                              'future_rework': 'different'})
    assert left.predict().to_dict() == right.predict().to_dict()
    assert left.snapshot() == right.snapshot()


def test_apm_states_roll_forward_and_checkpoint_restore_is_deterministic():
    predictor = CausalBottleneckPredictor()
    for now, state in ((0, 'productive'), (60, 'productive'), (120, 'blocked'),
                       (180, 'starved'), (240, 'inactive')):
        predictor.update_observation({'observed_at_s': now, 'stations': [_station(now, state)], 'corridors': []})
    apm = predictor.predict().to_dict()['apm_stations'][0]
    assert apm['blocked_share'] > 0 and apm['starved_share'] > 0
    saved = predictor.snapshot()
    expected = predictor.predict().to_dict()
    predictor.update_observation({'observed_at_s': 300, 'stations': [_station(300, 'productive')], 'corridors': []})
    predictor.restore(saved)
    assert predictor.predict().to_dict() == expected
    predictor.update_observation({'observed_at_s': 10, 'stations': [_station(10, 'inactive')], 'corridors': []})
    assert predictor.predict().observed_at_s == 10


def test_forecasting_snapshot_does_not_mutate_predictor_and_alias_bookings_deduplicate():
    predictor = CausalBottleneckPredictor()
    predictor.update_observation({'observed_at_s': 60, 'stations': [_station(60)], 'corridors': []})
    before = predictor.snapshot()
    calendar = SimpleNamespace(
        follow_meta={'lane:one': {'group_id': 'g1'}},
        bookings={'lane:one': [(70, 100, 'job-1')], 'conflict:g1': [(70, 100, 'job-1')]},
        follow_bookings={'lane:one': [(70, 100, 1, 'job-1', 3, 1)],
                         'corridor:g1': [(70, 100, 1, 'job-1')]},
    )
    fake_engine = SimpleNamespace(calendar=calendar, agents=[])
    rows, waiters = predictor._corridor_observation(fake_engine, 60)
    assert waiters == 0
    assert rows == [{'resource': 'corridor:g1', 'occupied_s': 30.0, 'active_waiters': 0,
                     'reservation_count': 1}]
    assert predictor.snapshot() == before


class _Pressure:
    def __init__(self, risk, starved=0.0):
        self.risk = risk
        self.starved = starved

    def pressure_risk(self):
        return self.risk

    def predict(self):
        return SimpleNamespace(to_dict=lambda: {'apm_stations': [{'starved_share': self.starved}]})


def _engine(now, risk, *, aged=False, starved=0.0):
    wagon = SimpleNamespace(spec=SimpleNamespace(id=1))
    return SimpleNamespace(now=now, _bottleneck_predictor=_Pressure(risk, starved),
                           _release_hold_queue=[wagon],
                           _exogenous_arrivals={1: now - (6000 if aged else 10)})


def test_proactive_m1_hysteresis_dwell_and_protection_guards():
    assert CoReSchedJointConfig().enable_proactive_bottleneck_governor is False
    controller = CoReSchedJointController(CoReSchedJointConfig(enable_proactive_bottleneck_governor=True))
    assert controller._proactive_admission_pressure(_engine(180, .8)) == (True, .8)
    assert controller._proactive_admission_pressure(_engine(240, .6))[0] is True
    assert controller._proactive_admission_pressure(_engine(360, .5))[0] is False
    protected = CoReSchedJointController(CoReSchedJointConfig(enable_proactive_bottleneck_governor=True))
    assert protected._proactive_admission_pressure(_engine(180, .9, aged=True))[0] is False
    assert protected._counts['proactive_m1_age_protected'] == 1
    starved = CoReSchedJointController(CoReSchedJointConfig(enable_proactive_bottleneck_governor=True))
    assert starved._proactive_admission_pressure(_engine(180, .9, starved=.4))[0] is False
    assert starved._counts['proactive_m1_suppressed_starvation'] == 1


def test_forecast_top_k_and_numeric_bounds():
    predictor = CausalBottleneckPredictor()
    stations = [_station(0, active_work_s=5000, queue_work_s=2000, queue_depth=4)]
    corridors = [{'resource': f'corridor:{i}', 'occupied_s': 1000, 'active_waiters': 4} for i in range(12)]
    predictor.update_observation({'observed_at_s': 0, 'stations': stations, 'corridors': corridors})
    forecast = predictor.predict().to_dict()
    assert len(forecast['horizon_900s']) <= 6
    assert len(forecast['horizon_1800s']) <= 6
    assert len(forecast['corridor_hotspots']) <= 6
    assert all(0 <= row['risk'] <= 1 for row in forecast['horizon_1800s'])
    assert forecast['causal_contract'] == 'strict_known_at_now'
