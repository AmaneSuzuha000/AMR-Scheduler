"""Verify railway co-design geometry, analytical bounds, and paired execution."""

import json
from collections import Counter

import pytest

from amr_sched.algorithms.bottleneck_capex import SizingAssumptions, compare, compare_with_layout
from amr_sched.unified_runtime.layout_codesign import (
    CODESIGN_LEVELS, build_codesign_layout, compute_structural_capacity_bound,
    optimize_codesign_portfolio, validate_six_graph_bundle,
)
from amr_sched.unified_runtime.scenario_loader import load_scenario
from amr_sched.unified_runtime.spatiotemporal_planner import T6
from experiments.v2100_codesign_sota.run_w1_layout_codesign import (
    OUTPUT, PRODUCTION_REGIMES, SEEDS, SaturatedEngine, _safe, case_plan, paired_comparisons,
    run_production, run_saturated,
)


@pytest.fixture(scope='module')
def layouts():
    base = load_scenario('railway03_slp')
    saved = base.to_dict()
    specs = [build_codesign_layout(base, level) for level in CODESIGN_LEVELS]
    assert specs[0] is base
    assert base.to_dict() == saved
    return specs


def test_six_graphs_and_capacity_load(layouts):
    ranks, bounds = [], []
    for spec, level in zip(layouts, CODESIGN_LEVELS):
        audit = validate_six_graph_bundle(spec)
        assert audit.valid and not audit.errors
        assert spec.runtime_bundle['G2']['required_routes'] == layouts[0].runtime_bundle['G2']['required_routes']
        assert spec.runtime_bundle['G2']['vehicle_classes'] == layouts[0].runtime_bundle['G2']['vehicle_classes']
        if level != CODESIGN_LEVELS[0]:
            assert spec.asset_origin == f'CODESIGN_{level.upper()}'
        cut = compute_structural_capacity_bound(spec, cycle_travel_s=300)
        ranks.append(cut.cycle_rank)
        bounds.append(cut.max_jobs_per_hour_bound)
        assert cut.max_mean_traveling_bound == pytest.approx(cut.max_jobs_per_hour_bound * 300 / 3600)
        assert cut.to_dict()['free_flow_traveling_projection'] == cut.max_mean_traveling_bound
        assert cut.to_dict()['traveling_projection_scope'] == 'free_flow_traveling_projection_at_cut_ceiling'
        assert cut.reference_tour_types == 8
        for row in cut.resources:
            if row['fraction_tours']:
                assert row['mu_jobs_per_hour'] == pytest.approx(3600 / (row['fraction_tours'] * row['h_r_s']))
    assert ranks[0] == 0 and all(a < b for a, b in zip(ranks, ranks[1:]))
    assert bounds == sorted(bounds) and bounds[-1] > bounds[0]


def test_live_g3_saturation_and_wait_attribution(layouts):
    baseline = run_saturated(layouts[0], seed=10021, fleet=100, planner=T6, horizon_s=3600)
    result = run_saturated(layouts[-1], seed=10021, fleet=100, planner=T6, horizon_s=3600)
    assert all(_safe(row) and row['reservation_backend'] == 'native' for row in (baseline, result))
    assert result['mean_traveling'] >= 10
    assert result['peak_traveling'] >= 15
    assert result['jobs_per_hour'] >= 2.5 * baseline['jobs_per_hour']
    assert result['reservation_wait_share'] < baseline['reservation_wait_share']
    engine = SaturatedEngine(10021, 12, 300, T6, scenario=layouts[-1])
    engine._settle()
    engine._advance_to(300)
    live = compute_structural_capacity_bound(layouts[-1], engine=engine)
    snapshot = {'rf_mars': {'event_time_accounting': engine.event_time_accounting()}}
    frame = compute_structural_capacity_bound(layouts[-1], engine=snapshot)
    assert live.selected_plan_incremental_shift_s
    assert live.wait_by_resource == frame.wait_by_resource
    assert sum(row['share'] for row in live.wait_by_resource) == pytest.approx(1)


@pytest.mark.parametrize('index,regime', list(enumerate(PRODUCTION_REGIMES, start=1)))
def test_live_production_g3(layouts, index, regime):
    row = run_production(layouts[index], seed=10041, regime=regime, planner=T6, horizon_s=3600)
    assert _safe(row) and row['reservation_backend'] == 'native'
    assert row['completed_transports'] > 0


def test_capex_traffic_ceiling(layouts):
    arguments = dict(stations=[dict(id='bogie-1', stage='bogie', busy_s=3400,
                                   queue=[1], finished_service_s=[100])], fleet_size=12,
                     fleet_work_s=[2400], working_s=3600, fleet_window_s=3600,
                     assumptions=SizingAssumptions())
    legacy = compare(**arguments)
    assert legacy == compare_with_layout(**arguments)
    cut = compute_structural_capacity_bound(layouts[0])
    sized = compare_with_layout(**arguments, structural_cut=cut)
    assert sized['bottleneck'] == 'traffic_topology'
    assert sized['comparison']['baseline_capacity'] == pytest.approx(cut.max_jobs_per_hour_bound / 8)
    assert sized['comparison']['fleet_only']['delta'] == sized['comparison']['bay_addition']['delta'] == 0


def test_capex_portfolio(layouts):
    result = optimize_codesign_portfolio(layouts[0], capex_budget=25, horizon_s=3600)
    investments = result['investments']
    assert len(investments) == 7
    assert all(row['safety_passed'] for row in investments)
    assert len({row['metrics']['demand_sha256'] for row in investments}) == 1
    assert all(row['cost'] <= 25 for row in investments if row['pareto_optimal'])
    assert investments[1]['delta_jobs_per_hour_per_cost'] == investments[1]['delta_jobs_per_hour'] / 25


def test_saved_panel_and_safety():
    raw = OUTPUT.read_bytes()
    assert b'\r' not in raw
    data = json.loads(raw)
    assert data['schema'] == 'amr.v2100.w1.layout_codesign.v1'
    assert data['protocol']['seeds'] == list(SEEDS)
    assert data['panel_complete']
    assert data['safety_failures'] == []
    assert Counter(row['suite'] for row in data['runs']) == {'1A': 180, '1B': 120}
    assigned = {(r['suite'], r['layout'], r['planner'], r['cell'], r['seed']) for r in data['runs']}
    assert assigned == {tuple(case[:5]) for case in case_plan()}
    assert all(_safe(row) for row in data['runs'])
    assert data['paired_comparisons'] == paired_comparisons(data['runs'])
