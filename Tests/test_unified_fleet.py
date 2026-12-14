"""Exercise guarded fleet saturation, clearance and backend determinism (G3)."""

from dataclasses import replace

import pytest

from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.rf_mars.stress_100agv import stress_workload
from amr_sched.unified_runtime import RFMarsEngine


@pytest.mark.parametrize(('scenario', 'fleet_size'), [('MAP01_v2', 100), ('Workshop-F', 128), ('railway03_slp', 200)])
def test_guarded_fleet_drains_with_step_run_and_native_parity(scenario, fleet_size):
    """Drain a shared-approach burst that uses every carrier; require the Windows Rust provider."""
    work = stress_workload(2001)
    work = replace(work, wagons=work.wagons[:3], background=tuple(
        replace(move, release_s=move.release_s % 32_400) for move in work.background[:240]))
    config = RunConfig(fleet_size=fleet_size, horizon_s=172_800, seed=2001, record_trace=True)
    native = RFMarsEngine(scenario, work, config, reservation_backend='native')
    python = RFMarsEngine(scenario, work, config, reservation_backend='python_fallback')
    assert native.provenance.backend == 'native' and native.provenance.fallback_reason is None
    assert python.provenance.backend == 'python_fallback' and python.provenance.fallback_reason
    result = native.run()
    peak_bookings = 0
    step_targets = (1200, *(i * config.horizon_s / 16 for i in range(1, 17)))
    for target_s in step_targets:
        stepped = python.step_to(target_s)
        peak_bookings = max(peak_bookings, len(stepped['reservations']))
    assert peak_bookings > 1
    assert result == stepped
    assert native.occupancy_trace == python.occupancy_trace
    assert result['fleet_size'] == len(result['carriers']) == fleet_size
    assert result['safety'] == {'conflicting_occupancy': 0, 'headway_violations': 0}
    assert result['liveness'] == {'unresolved_internal_deadlocks': 0, 'stalled_routes': (),
                                  'pending_transports': 0, 'active_tours': 0}
    jobs = result['transports']
    assert len(jobs) == 264 and len({job['agent'] for job in jobs}) == fleet_size
    assert all(job['released_s'] <= job['assigned_s'] <= job['departed_s'] <= job['picked_s']
               <= job['delivered_s'] <= job['returned_home_s'] <= config.horizon_s for job in jobs)
    assert all(wagon['completed_s'] is not None for wagon in result['wagons'])
    assert not native._active_resources and not result['reservations']
