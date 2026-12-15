"""Stage B+ checks for the IS3AP common static subproblem and sequential dispatch."""
from __future__ import annotations

import dataclasses

import pytest

from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import UnifiedSession
from amr_sched.unified_runtime.is3ap_common import (
    IS3APInstance,
    canonical_is3ap_instances,
    replay_is3ap_solution,
    solve_is3ap_common,
)


@pytest.mark.parametrize('instance', canonical_is3ap_instances(), ids=lambda item: item.name)
def test_is3ap_canonical_instances_are_exact_and_replay_verified(instance):
    solution = solve_is3ap_common(instance, time_limit_s=10.0)
    assert solution.optimal is True
    assert solution.makespan_s is not None
    replay = replay_is3ap_solution(instance, solution)
    assert replay['ok'] is True
    assert replay['replayed_makespan_s'] == solution.makespan_s
    relaxed = solve_is3ap_common(instance, time_limit_s=10.0, supply_enabled=False)
    assert relaxed.optimal is True
    assert relaxed.makespan_s is not None
    assert relaxed.makespan_s <= solution.makespan_s


def test_is3ap_replay_rejects_tampered_solution_and_timing():
    instance = canonical_is3ap_instances()[0]
    solution = solve_is3ap_common(instance, time_limit_s=10.0)
    assert solution.optimal is True
    bad_makespan = dataclasses.replace(solution, makespan_s=solution.makespan_s - 1)
    assert replay_is3ap_solution(instance, bad_makespan)['ok'] is False
    first = solution.agv_order[0]
    second = solution.agv_order[1]
    swapped_route = (second, first, *solution.agv_order[2:])
    bad_route = dataclasses.replace(solution, agv_order=swapped_route)
    assert replay_is3ap_solution(instance, bad_route)['ok'] is False
    bad_moves = list(map(list, solution.move_start_s))
    bad_moves[0][0] = max(0, bad_moves[0][0] - 1)
    bad_moves[0][1] = max(0, bad_moves[0][1] - 1)
    early = dataclasses.replace(solution, move_start_s=tuple(map(tuple, bad_moves)))
    replay = replay_is3ap_solution(instance, early)
    assert replay['ok'] is False
    assert any('AGV route' in error or 'station' in error or 'transport' in error
               for error in replay['errors'])


def test_is3ap_instance_restricts_to_level0_scope():
    instance = canonical_is3ap_instances()[0]
    with pytest.raises(ValueError, match='one AGV and one AMR'):
        dataclasses.replace(instance, num_agv=2)
    with pytest.raises(ValueError, match='one AGV and one AMR'):
        dataclasses.replace(instance, num_amr=2)
    with pytest.raises(ValueError, match='continuous'):
        dataclasses.replace(instance, supply_strategy='batch')
    with pytest.raises(ValueError):
        IS3APInstance('bad-shape', ((1, 2), (3,)), ((0, 1, 0, 0), (1, 0, 0, 0),
                                                   (0, 0, 0, 0), (0, 0, 0, 0)))


def _workload():
    return Workload((WagonSpec(0, 0, 3, (4, 5, 6, 7), 2),))


def test_supply_dispatch_mode_is_validated_and_preserved():
    session = UnifiedSession.from_preset(
        'seq-dispatch', 'railway03_slp', preset='M2-Ext', workload=_workload(),
        config=RunConfig(fleet_size=24, horizon_s=600), tick_s=600,
        wall_clock=lambda: 0, frame_retention=1,
        supply_dispatch_mode='sequential_decoupled',
    )
    assert session._engine.supply_dispatch_mode == 'sequential_decoupled'
    session.run(600)
    assert session._engine.supply_dispatch_mode == 'sequential_decoupled'
    with pytest.raises(ValueError, match='supply_dispatch_mode'):
        UnifiedSession.from_preset(
            'bad-seq', 'railway03_slp', workload=_workload(),
            config=RunConfig(fleet_size=24, horizon_s=600), tick_s=600,
            wall_clock=lambda: 0, frame_retention=1, supply_dispatch_mode='invalid',
        )
