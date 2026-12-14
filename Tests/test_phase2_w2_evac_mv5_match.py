"""Wave 2 evacuation transactions, geometric certification, and admission matching."""

from collections import defaultdict
from copy import deepcopy
from dataclasses import replace
from time import perf_counter
from types import SimpleNamespace

import numpy as np
import pytest

from amr_sched.algorithms.deta import DETA
from amr_sched.allocation.rule_based import RuleBasedAllocator, _maximum_cardinality_min_cost
from amr_sched.entities import Agv, Task
from amr_sched.network import Edge, Network, Node
from amr_sched.reservation import ReservationTable
from amr_sched.rf_mars.schema import Capacity
from amr_sched.unified_runtime import corridor_evacuation as evacuation
from amr_sched.unified_runtime.bottleneck_predictor import CausalBottleneckPredictor
from amr_sched.unified_runtime.map_maturity import MapMaturityLevel, certify_map_maturity
from amr_sched.unified_runtime.models import freeze, plain
from amr_sched.unified_runtime.rf_mars_engine import _Claim, _GuardedCalendar
from amr_sched.unified_runtime.scenario_loader import load_scenario
from amr_sched.unified_runtime.six_graph_validator import geometry_digest, validate_scenario


class EvacuationEngine:
    """Exercise the real refuge search and transaction using small deterministic routes."""

    def __init__(self, *, shared=False, fail=False, invariant=False):
        self.now = 10
        self.router = SimpleNamespace(arc_time=lambda vehicle, arc: 1)
        self.calendar = _GuardedCalendar((), {}, ReservationTable)
        self.topology = SimpleNamespace(staging={'small', 'large'}, arcs=())
        self.nodes = {name: SimpleNamespace(capacity=Capacity(1, units))
                      for name, units in [('small', 1), ('large', 3)]}
        self.occupants = defaultdict(dict)
        self._berth_pending = {}
        self._evacuation_exempt = {}
        self._evacuation_returns = {}
        self._servo_dock_cache = {}
        self._immobilized_agents = set()
        self._fleet_unavailable = set()
        self._resource_locks = {}
        self._base_closed = {}
        self.active_closures = {}
        self._closure_timeline = {}
        self._closure_resource_groups = {}
        self.event_log = []
        self.dirty = False
        self.fail = fail
        self.invariant = invariant
        self.agents = []
        for aid, footprint in enumerate((1, 3, 1, 1)):
            job = SimpleNamespace(id=aid + 10, picked_s=1 if aid == 2 else None,
                                  delivered_s=None)
            step = SimpleNamespace(resource='lane:blocked', seconds=1)
            self.agents.append(SimpleNamespace(
                id=aid, vehicle=SimpleNamespace(footprint=footprint), job=job,
                home='parked' if aid == 3 else f'home-{aid}', resource='node:origin',
                steps=(step,), index=0, visited={'old'}, repeated=True,
            ))
        self.agents.append(SimpleNamespace(id=4, home='faulted', resource='node:faulted',
                                           vehicle=SimpleNamespace(footprint=1),
                                           visited=set()))
        self.topology.nodes = self.nodes
        self.shared = shared

    def _plan_sipp_tail(self, owner, src, tail, ready, footprint, **kwargs):
        return 0, tail, None

    def _verify_and_commit_cbf_tail(self, agent, src, ready, wait, built, bundle, **kwargs):
        self._evacuation_exempt[agent.id] = frozenset({'staged'})
        self._evacuation_returns[agent.id] = {'staged': True}
        self._servo_dock_cache[agent.id] = 'staged'
        self.event_log.append(('staged', agent.id))
        if agent.id == 1 and self.fail:
            raise RuntimeError('injected after carrier zero')
        if agent.id == 1 and self.invariant:
            raise AssertionError('injected invariant failure')
        berth = built[-1].resource
        self.calendar.commit(((_Claim(berth, ready, ready + 5, str(agent.job.id)),), ()))
        self._berth_pending[agent.id] = kwargs['new_home']
        agent.steps = built
        agent.visited = {'staged'}
        agent.repeated = False
        return True


def _evacuation_fixture(monkeypatch, **kwargs):
    engine = EvacuationEngine(**kwargs)
    monkeypatch.setattr(evacuation, '_retreat_chain', lambda eng, agent: ())
    monkeypatch.setattr(evacuation, '_origin', lambda eng, agent:
                        ('parked' if agent.id == 3 else 'origin', 10, False))

    def candidates(eng, agent, search, src):
        berths = ['large'] if eng.shared else ['small', 'large']
        return tuple((0, i, berth, (),
                      (SimpleNamespace(resource=f'lane:{berth}', source='origin', target=berth),))
                     for i, berth in enumerate(berths))

    monkeypatch.setattr(evacuation, '_candidates', candidates)
    return engine


def _live_state(engine):
    return deepcopy((dict(engine.calendar.bookings), dict(engine.calendar.follow_bookings),
                     engine.calendar.epoch, engine.calendar.closure_exempt,
                     engine._berth_pending, engine._evacuation_exempt,
                     engine._evacuation_returns, engine._servo_dock_cache,
                     [(a.id, a.steps, a.visited, a.repeated) for a in engine.agents[:-1]],
                     dict(engine.occupants), engine.event_log, engine.dirty))


def test_heterogeneous_cohort_excludes_loaded_and_parked(monkeypatch):
    engine = _evacuation_fixture(monkeypatch)
    epoch = engine.calendar.epoch
    result = evacuation.plan_corridor_evacuation(engine, 4, {'lane:blocked'})
    assert [(row[0], row[1]) for row in result.evacuated] == [(0, 'small'), (1, 'large')]
    assert set(result.infeasible) == {(2, evacuation.LOADED_CARRIER_UNSUPPORTED),
                                      (3, evacuation.NO_BYPASS_PATH)}
    assert engine.calendar.epoch == epoch + 1
    assert engine._berth_pending == {0: 'small', 1: 'large'}
    assert engine._evacuation_exempt == {0: frozenset({'staged'}), 1: frozenset({'staged'})}
    assert engine.calendar.closure_exempt == frozenset()


def test_immovable_carrier_is_excluded_before_refuge_matching(monkeypatch):
    engine = _evacuation_fixture(monkeypatch, shared=True)
    engine._fleet_unavailable.add(1)
    result = evacuation.plan_corridor_evacuation(engine, 4, {'lane:blocked'})
    assert [(row[0], row[1]) for row in result.evacuated] == [(0, 'large')]
    assert result.hall_agents == ()


def test_hall_deficiency_for_shared_compatible_refuge(monkeypatch):
    engine = _evacuation_fixture(monkeypatch, shared=True)
    before = _live_state(engine)
    result = evacuation.plan_corridor_evacuation(engine, 4, {'lane:blocked'})
    assert result.evacuated == ()
    assert {(aid, reason) for aid, reason in result.infeasible if aid < 2} == {
        (0, evacuation.INSUFFICIENT_REFUGES), (1, evacuation.INSUFFICIENT_REFUGES)}
    assert result.hall_agents == (0, 1)
    assert result.hall_refuges == ('large',)
    assert _live_state(engine)[:10] == before[:10]


@pytest.mark.parametrize('mode', ['exception', 'invariant'])
def test_mid_sweep_failure_publishes_zero_live_mutations(monkeypatch, mode):
    engine = _evacuation_fixture(monkeypatch, fail=mode == 'exception',
                                 invariant=mode == 'invariant')
    before = _live_state(engine)
    with pytest.raises((RuntimeError, AssertionError), match='injected'):
        evacuation.plan_corridor_evacuation(engine, 4, {'lane:blocked'})
    assert _live_state(engine) == before


def test_backend_failure_during_transaction_publication_preserves_live_state(monkeypatch):
    engine = _evacuation_fixture(monkeypatch)
    before = _live_state(engine)
    from amr_sched.unified_runtime import cohort_evacuation
    clone = cohort_evacuation.clone_calendar
    calls = 0

    def fail_second_clone(calendar):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError('injected backend publication failure')
        return clone(calendar)

    monkeypatch.setattr(cohort_evacuation, 'clone_calendar', fail_second_clone)
    with pytest.raises(RuntimeError, match='publication failure'):
        evacuation.plan_corridor_evacuation(engine, 4, {'lane:blocked'})
    assert _live_state(engine) == before


def test_corridor_observation_clips_each_forecast_horizon():
    engine = SimpleNamespace(calendar=SimpleNamespace(
        bookings={'lane:a': [(50, 150, 'past'), (990, 1050, 'cross'),
                             (1200, 1400, 'later'), (5000, 9000, 'future')]},
        follow_bookings={}, follow_meta={}), _closure_resource_groups={},
        topology=SimpleNamespace(arcs=()), agents=[])
    rows, _ = CausalBottleneckPredictor._corridor_observation(engine, 100, 900)
    assert rows[0]['occupied_s'] == 60
    assert rows[0]['reservation_count'] == 2
    longer, _ = CausalBottleneckPredictor._corridor_observation(engine, 100, 1800)
    assert longer[0]['occupied_s'] == 310
    predictor = CausalBottleneckPredictor()
    predictor.update_observation(dict(observed_at_s=100, corridors=[dict(rows[0], occupied_900s=60)]))
    forecast = predictor.predict().to_dict()
    assert forecast['horizon_900s'][0]['workload_s'] == 60


@pytest.mark.parametrize('scenario', ['railway03_slp', 'Workshop-F', 'MAP01_v2', 'wheelset_workshop_v2'])
def test_all_formal_maps_remain_mv5_with_immutable_geometry_digest(scenario):
    spec = load_scenario(scenario)
    audit = validate_scenario(spec)
    report = certify_map_maturity(spec)
    assert audit.valid, audit.errors
    assert report.level is MapMaturityLevel.MV5, report.blockers
    assert report.geometry_sha256 == audit.summary['geometry_sha256'] == geometry_digest(spec)
    edges = plain(spec.edges)
    edges[0]['length_m'] = 0.001
    mutated = replace(spec, edges=freeze(edges))
    assert geometry_digest(mutated) != report.geometry_sha256
    assert not validate_scenario(mutated).valid
    assert certify_map_maturity(mutated).level < MapMaturityLevel.MV5
    with pytest.raises(TypeError):
        spec.edges[0]['length_m'] = 0.001


@pytest.mark.parametrize('section,key,value', [
    ('edges', 'width_m', float('nan')), ('edges', 'length_m', float('inf')),
    ('edges', 'a_max', 0), ('edges', 's1_m', -1), ('edges', 'v_max', float('inf')),
    ('nodes', 'width_m', float('nan')), ('nodes', 'length_m', 0),
    ('nodes', 'a_max', -1), ('nodes', 's1_m', 0), ('nodes', 'v_max', float('inf')),
    ('nodes', 'xy_m', [float('nan'), 1]),
    ('bays', 'width_m', float('nan')), ('bays', 'length_m', -1),
    ('bays', 'a_max', 0), ('bays', 's1_m', 0), ('bays', 'v_max', float('inf')),
    ('bays', 'area_m2', 0), ('bays', 'width_m', None),
    ('bays', 'xy_m', [1, float('inf')]),
    ('bays', 'polygon', [[0, 0], [1, 1], [2, 2]]),
])
def test_mv5_rejects_invalid_numeric_dimensions(section, key, value):
    spec = load_scenario('Workshop-F')
    bundle = plain(spec.runtime_bundle)
    target = bundle['G1' if section == 'bays' else 'G2'][section][0]
    target[key] = value
    changed = replace(spec, runtime_bundle=freeze(bundle))
    assert not validate_scenario(changed).valid
    assert certify_map_maturity(changed).level < MapMaturityLevel.MV5


@pytest.mark.parametrize('defect', ['overlap', 'tiny-single'])
def test_mv5_rejects_duplicate_physical_capacity_and_small_single_bays(defect):
    spec = load_scenario('Workshop-F')
    bundle = plain(spec.runtime_bundle)
    bays = plain(spec.bays)
    bay = next(bay for bay in bays if bay.get('kind') == 'parking')
    duplicate = deepcopy(bay)
    duplicate['id'] = 'parking-duplicate'
    if defect == 'overlap':
        duplicate['bounds']['x_min_m'] += 0.01
        duplicate['bounds']['x_max_m'] += 0.01
    else:
        duplicate['capacity'] = {'slots': 1, 'units': 1}
        duplicate['bounds']['x_max_m'] = duplicate['bounds']['x_min_m'] + 0.5
        duplicate['bounds']['y_max_m'] = duplicate['bounds']['y_min_m'] + 0.5
        bays.remove(bay)
    bays.append(duplicate)
    bundle['G1']['bays'] = deepcopy(bays)
    changed = replace(spec, bays=freeze(bays), runtime_bundle=freeze(bundle))
    assert not validate_scenario(changed).valid
    report = certify_map_maturity(changed)
    assert report.level < MapMaturityLevel.MV5
    expected = 'overlap' if defect == 'overlap' else '2 m^2'
    assert any(expected in error for error in report.blockers)


def test_rule_based_hungarian_uses_all_idle_agvs():
    network = Network()
    for name in ['isolated', 'start', 'pickup', 'dropoff']:
        network.add_node(Node(name, 0, 0))
    network.add_edge(Edge('start', 'pickup', 1))
    network.add_edge(Edge('pickup', 'dropoff', 1))
    agvs = [Agv('A0', start_node='isolated'), Agv('A1', start_node='start')]
    task = Task('T0', 'pickup', 'dropoff')
    result = RuleBasedAllocator(assign='hungarian').allocate(network, agvs, [task], 0, 1.0, {})
    assert result == [(agvs[1], task)]


def test_rectangular_matching_minimizes_cost_at_maximum_cardinality():
    matrix = np.array([[0, 1e20, np.inf], [0, np.inf, np.inf],
                       [np.inf, 2e20, 3e20], [np.inf, np.inf, np.inf]])
    pairs = _maximum_cardinality_min_cost(matrix)
    assert len(pairs) == 3
    assert sum(matrix[i, j] for i, j in pairs) == 4e20
    assert _maximum_cardinality_min_cost([[np.inf], [np.nan]]) == []
    assert len(_maximum_cardinality_min_cost([[np.inf, 1], [2, np.inf]])) == 2
    assert _maximum_cardinality_min_cost([[-1e308, 1e308], [1e308, -1e308]]) == [(0, 0), (1, 1)]


@pytest.mark.parametrize('large', [False, True])
@pytest.mark.parametrize('aged', [False, True])
def test_deta_preserves_cardinality_across_fresh_fallback_and_age_stages(large, aged):
    jobs = [SimpleNamespace(id=i, released_s=-1000 if aged and i == 0 else 0,
                            due_s=i, phase='outbound', component='wheelset') for i in range(2)]
    carriers = [SimpleNamespace(id=i) for i in range(2)]
    scale = 1e100 if large else 1
    costs = {(0, 0): scale, (0, 1): 2 * scale, (1, 0): 2 * scale,
             (1, 1): float('inf')}
    result = DETA(waiting_s=100).propose(0, jobs, carriers, costs)
    assert {(request.job_id, request.carrier_id) for request in result} == {(0, 1), (1, 0)}


def test_deta_scale_remains_below_200ms():
    carriers = [SimpleNamespace(id=i) for i in range(32)]
    jobs = [SimpleNamespace(id=i, released_s=0, due_s=i, phase='outbound', component='wheelset')
            for i in range(800)]
    costs = {(i, j): float((i * 17 + j * 13) % 101) * 1e100
             for i in range(32) for j in range(800)}
    started = perf_counter()
    result = DETA().propose(0, jobs, carriers, costs)
    assert len(result) == 32
    assert perf_counter() - started < 0.2
