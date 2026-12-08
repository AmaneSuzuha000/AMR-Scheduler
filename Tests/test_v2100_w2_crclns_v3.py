"""Adversarial certificates and end-to-end replay for the v3 joint-shop benchmark."""
from itertools import product
import json
import re
from random import Random
from time import perf_counter

import numpy as np
import pytest
from scipy.optimize import linprog
from scipy.sparse import csr_matrix

from experiments.v260_integrated_prod_logistics.exact_joint_cpsat import (
    Instance, Slot, Task, Vehicle, Wagon, make_instance, verify_joint_schedule,
)
from experiments.v2100_codesign_sota.crc_lns_v3 import (
    CPSAT_Warm15s, CRC_LNS_v3, HGTS_XLG23, SPGA_JL26, TS_BDY23, SequenceInsertionV280, Shop,
    _CriticalGraph, _GeneticShop, _dual_certified_lp_lb, _structure, bounds_v3,
    coupled_multi_pool_ti_lp_lb, exact_assignment_deadhead_lb,
)
from experiments.v2100_codesign_sota.run_w2_crc_lns_v3 import (
    ARMS, ARM_V3, CASES_V3, COMPARATORS, OUTPUT, PRIOR_OUTPUT, WIDTHS_V3, _wilcoxon, paired_statistics,
)
from experiments.v290_world_sota.crc_lns_v290 import _earliest_and_wagon_tails, deadhead_lower_bound


def test_assignment_relaxation_on_50_random_feasible_schedules():
    rng = Random(2814)
    for width in (3, 4, 5, 6, 8, 10, 12, 15):
        shop = Shop(make_instance(10120 + width, width))
        assignment = exact_assignment_deadhead_lb(shop)
        assert assignment >= deadhead_lower_bound(shop)
        genetic_shop = _GeneticShop(shop, SequenceInsertionV280(shop), rng)
        for _ in range(7 if width in (3, 15) else 6):
            value, plan = genetic_shop.decode(genetic_shop.random())
            verified = verify_joint_schedule(shop.instance, plan)
            assert verified['valid'] and verified['objective'] == value
            assert assignment <= verified['deadhead']


def test_assignment_accepts_zero_to_all_active_vehicles_and_charges_home():
    points = {'A': (0, 0), 'B': (10, 0), 'C': (15, 0)}
    fleet = tuple(Vehicle(f'V{i}', 'A', ('part',), 1, 1, 1) for i in range(3))
    # All transitions and home starts cost 10. A real assignment with fewer
    # vehicles leaves unused home columns, and more than one dummy end slot.
    tasks = tuple(Task(f'{i}.move', i, (), 'AGV', pickup='B', dropoff='A', component='part', payload=1)
                  for i in range(3))
    wagons = tuple(Wagon(0, 100, 1, 'standard', t.id) for t in tasks)
    inst = Instance(9, wagons, tasks, {}, fleet, points)
    lower = exact_assignment_deadhead_lb(Shop(inst))
    assert lower == 30
    for active in (1, 2, 3):
        plan = {t.id: Slot(10 + (i // active) * 22, 22 + (i // active) * 22, fleet[i % active].id)
                for i, t in enumerate(tasks)}
        audit = verify_joint_schedule(inst, plan)
        assert audit['valid'] and lower == audit['deadhead']
    no_trips = (Task('done', 0, (), 'bay', 1),)
    empty_inst = Instance(9, (Wagon(0, 20, 1, 'standard', 'done'),), no_trips, {'bay': 1}, fleet, points)
    assert exact_assignment_deadhead_lb(Shop(empty_inst)) == 0


def _coupled(shop, horizon):
    earliest, tail, ancestors = _earliest_and_wagon_tails(shop)
    pools = [([task for task in shop.jobs.values() if task.resource == name], cap)
             for name, cap in shop.instance.bays.items()]
    return coupled_multi_pool_ti_lp_lb(shop, pools, earliest, tail, horizon, ancestors)


@pytest.mark.parametrize('horizon', [0, 1, 60])
def test_coupled_lp_non_ancestor_counterexample(horizon):
    done = Task('0.done', 0, (), 'bayA', 1)
    extra = Task('0.extra', 0, (), 'bayA', 10)
    after = Task('0.after', 0, (done.id, extra.id), 'bayB', 2)
    for tasks in ((done, extra), (done, extra, after)):
        shop = Shop(Instance(1, (Wagon(0, 100, 1, 'standard', done.id),), tasks,
                             {'bayA': 1, 'bayB': 1}, (), {}))
        check = verify_joint_schedule(shop.instance, shop.build('fifo'))
        assert check['valid'] and check['objective'] == 8
        assert _coupled(shop, horizon) == (8, True)


def test_coupled_lp_precedence_strength_and_overflow_boundaries():
    # A and B each have their own unary pool. A long non-ancestor predecessor
    # can overflow with its successor. The second chain fits exactly at H=4.
    tasks = (Task('u', 0, (), 'A', 2), Task('v', 0, ('u',), 'B', 2),
             Task('long', 0, (), 'A', 9), Task('after', 0, ('long',), 'B', 2))
    inst = Instance(1, (Wagon(0, 3, 1, 'standard', 'v'),), tasks, {'A': 1, 'B': 1}, (), {})
    shop = Shop(inst)
    schedule = {'u': Slot(0, 2, 'A:1'), 'v': Slot(2, 4, 'B:1'),
                'long': Slot(2, 11, 'A:1'), 'after': Slot(11, 13, 'B:1')}
    audit = verify_joint_schedule(inst, schedule)
    assert audit['valid'] and audit['objective'] == 36
    for horizon in (0, 1, 2, 3, 4, 11, 13, 60):
        assert _coupled(shop, horizon) == (36, True)


def test_coupled_bound_on_frozen_exact_optima():
    prior = json.loads(PRIOR_OUTPUT.read_bytes())
    count = 0
    for row in prior['instances']:
        exact = row['reference']
        if exact['status'] != 'OPTIMAL':
            continue
        count += 1
        shop = Shop(make_instance(row['seed'], row['W']))
        audit = verify_joint_schedule(shop.instance, {k: Slot(**v) for k, v in exact['schedule'].items()})
        assert audit['valid'] and audit['objective'] == exact['objective'] == exact['cp_lower_bound']
        bounds = bounds_v3(shop)
        assert bounds['dual_certified']
        assert bounds['tight'] <= audit['objective']
        assert bounds['coupled_multi_pool_ti_lp'] <= audit['objective'] - audit['deadhead']
        assert deadhead_lower_bound(shop) <= bounds['exact_assignment_deadhead_lb'] <= audit['deadhead']
    assert count >= 12


def test_dual_certificate_rejects_negative_unbounded_reduced_cost():
    objective = np.array([1., 0.])
    ub = csr_matrix([[-1., -5e-10]])
    rhs = np.array([-100.])
    res = linprog(objective, A_ub=ub, b_ub=rhs, bounds=(0, None), method='highs')
    assert _dual_certified_lp_lb(objective, ub, rhs, None, None, np.zeros(2), np.full(2, np.inf), res) == (0, False)


@pytest.mark.parametrize('solver', [TS_BDY23, HGTS_XLG23, SPGA_JL26, CPSAT_Warm15s, CRC_LNS_v3])
def test_solver_smoke(solver):
    shop = Shop(make_instance(10051, 3))
    bounds = bounds_v3(shop)
    deadline = perf_counter() + .7
    args = (bounds['tight'],) if solver in (CPSAT_Warm15s, CRC_LNS_v3) else ()
    plan, metrics = solver(shop, deadline, *args)
    audit = verify_joint_schedule(shop.instance, plan)
    assert audit['valid'] and audit['objective'] >= bounds['tight']
    if solver is CPSAT_Warm15s:
        assert audit['objective'] >= metrics['cp_lower_bound'] >= bounds['tight']
    else:
        assert metrics['sequence_evaluations'] > 0


def test_move_bound_and_queue_edits_against_independent_verifier():
    shop = Shop(make_instance(10073, 8))
    original = shop.build('coupled')
    graph = _CriticalGraph(shop, original, _structure(shop))
    evaluator = SequenceInsertionV280(shop)
    feasible = 0
    for move in graph.moves(Random(19), radius=3):
        edits = graph.edits(move)
        if not edits:
            continue
        plan = evaluator.evaluate(graph.apply(move), {}, True)
        if plan is not None:
            feasible += 1
            audit = verify_joint_schedule(shop.instance, plan)
            assert audit['valid'] and graph.lower_bound(edits) <= audit['objective']
    assert feasible >= 50


def test_wilcoxon_exact_ties_zero_and_direction():
    delta = [-4, 4, -3, -2, -2, 0]
    doubled_ranks = [9, 9, 6, 3, 3]
    observed = sum(r for d, r in zip(delta, doubled_ranks) if d > 0)
    totals = [sum(sign * r for sign, r in zip(signs, doubled_ranks)) for signs in product((0, 1), repeat=5)]
    two_sided = sum(t <= observed or t >= sum(doubled_ranks) - observed for t in totals) / len(totals)
    assert _wilcoxon(delta) == (4.5, two_sided)
    assert _wilcoxon([0, 0]) == (0, 1)


def test_full_artifact_replay_and_reproduce_holm():
    raw = OUTPUT.read_bytes()
    assert raw.endswith(b'\n') and b'\r' not in raw
    assert re.search(rb'[a-zA-Z]:[\\/]|\\\\Users\\\\', raw) is None
    assert not raw.startswith(b'\xef\xbb\xbf')
    data = json.loads(raw)
    assert data['complete'] and not data['smoke']
    rows, summary = data['instances'], data['summary']
    assert [(r['seed'], r['W']) for r in rows] == list(CASES_V3)
    assert data['search_budget_s'] == 15 and data['reference_budget_s'] == 60
    assert summary['instances'] == 50 and summary['schedules'] == 350
    assert summary['dual_certified_instances'] == 50
    assert summary['exact_lb_soundness']['exact_instances'] >= 12
    assert summary['exact_lb_soundness']['all_bounds_sound']
    assert summary['verifier_violations'] == summary['negative_bound_gaps'] == 0
    assert summary['v3_search_budget_overruns'] == 0
    assert summary['max_v3_cp_repair_s'] <= 1.5
    assert data['comparisons'] == paired_statistics(rows)
    for width in WIDTHS_V3:
        panel = [r for r in rows if r['W'] == width]
        assert len(panel) == 5
        assert data['by_W'][str(width)]['comparisons'] == paired_statistics(panel)
    for row in rows:
        shop = Shop(make_instance(row['seed'], row['W']))
        bounds = row['lower_bounds']
        assert bounds['dual_certified'] and bounds['tight'] >= bounds['tight_v290']
        assert set(row['arms']) == set(ARMS)
        for name, arm in row['arms'].items():
            audit = verify_joint_schedule(shop.instance, {k: Slot(**v) for k, v in arm['schedule'].items()})
            assert audit['valid'] and audit['objective'] == arm['objective']
            assert audit['deadhead'] >= bounds['exact_assignment_deadhead_lb']
            assert audit['objective'] - audit['deadhead'] >= bounds['coupled_multi_pool_ti_lp']
            assert arm['certified_gap_percent'] >= 0.0
            assert arm['verify_elapsed_s'] >= 0 and arm['search_elapsed_s'] > 0
            if name == ARM_V3:
                assert arm['search_elapsed_s'] <= 15.0
    adjusted = 0.
    for i, name in enumerate(sorted(COMPARATORS, key=lambda k: data['comparisons'][k]['wilcoxon_p'])):
        row = data['comparisons'][name]
        adjusted = min(1., max(adjusted, (len(COMPARATORS) - i) * row['wilcoxon_p']))
        assert row['holm_p'] == adjusted
