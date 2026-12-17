"""Focused H0 acceptance-window accounting checks (also valid under ``python -O``)."""
from __future__ import annotations

import math
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from amr_sched.unified_runtime.acceptance_window import audit_window

ROOT = Path(__file__).resolve().parents[1]


def require(condition: bool, message: str = 'requirement failed') -> None:
    if not condition:
        raise AssertionError(message)


def wagon(release_s, completed_s=None):
    return SimpleNamespace(
        spec=SimpleNamespace(release_s=release_s),
        completed_s=completed_s,
    )


def job(
    job_id,
    released_s,
    delivered_s=None,
    *,
    assigned_s=None,
    agent=None,
    component='bogie',
    phase='outbound',
):
    return SimpleNamespace(
        id=job_id,
        released_s=released_s,
        delivered_s=delivered_s,
        assigned_s=assigned_s,
        agent=agent,
        component=component,
        phase=phase,
    )


def expect_value_error(wagons, jobs, start=100, end=200, horizon=1000) -> None:
    try:
        audit_window(wagons, jobs, start, end, horizon, {1})
    except ValueError:
        return
    raise AssertionError('expected ValueError')


def test_half_open_release_completion_and_wip_conservation() -> None:
    wagons = [
        wagon(50),               # WIP at both boundaries.
        wagon(100),              # Released at start: cohort, but not initial WIP.
        wagon(200),              # Released at end: excluded from cohort and WIP.
        wagon(50, 200),          # Completion at end remains in final WIP.
        wagon(50, 150),          # The sole completion inside the window.
    ]
    result = audit_window(wagons, [], 100, 200, 200, {1})
    require(result['wip_window_start'] == 3)
    require(result['wip_window_end'] == 3)
    require(result['release_cohort'] == 1)
    require(result['backlog_growth'] == 0)
    require(
        result['wip_window_start'] + result['release_cohort'] - 1
        == result['wip_window_end']
    )


def test_wip_conservation_rejects_inconsistent_completion() -> None:
    # This window completion predates its own release, breaking exact conservation.
    expect_value_error([wagon(150, 50)], [])


def test_three_hour_observed_and_overdue_classes() -> None:
    result = audit_window(
        [wagon(0, 10800), wagon(0, 10801), wagon(0)],
        [],
        0,
        1,
        20000,
        {1},
    )
    require(result['flow_3h_counts'] == {
        'on_time': 1,
        'late': 1,
        'overdue_open': 1,
        'censored': 0,
    })
    require(result['flow_3h_lower_pct'] == 100.0 / 3.0)
    require(result['flow_3h_upper_pct'] == 100.0 / 3.0)


def test_three_hour_censoring_boundaries_and_unobserved_completion() -> None:
    at_deadline = audit_window([wagon(0)], [], 0, 1, 10800, {1})
    require(at_deadline['flow_3h_counts']['censored'] == 1)
    require(at_deadline['flow_3h_lower_pct'] == 0.0)
    require(at_deadline['flow_3h_upper_pct'] == 100.0)

    before_deadline = audit_window([wagon(100)], [], 100, 101, 10800, {1})
    require(before_deadline['flow_3h_counts']['censored'] == 1)

    # The actual late completion is after the observation horizon, so it is
    # right-censored rather than observed as late.
    unobserved = audit_window([wagon(0, 20000)], [], 0, 1, 10000, {1})
    require(unobserved['flow_3h_counts']['censored'] == 1)
    require(unobserved['flow_3h_counts']['late'] == 0)


def test_cross_line_window_followup_unverified_and_outstanding() -> None:
    jobs = [
        job(1, 110, 150, assigned_s=120, agent=1, component='bogie'),
        job(2, 110, 250, assigned_s=120, agent=1, component='wheelset'),
        job(3, 110, 150, component='coupler', agent=1),
        job(4, 110, 250, assigned_s=120, agent=2, component='brake_valve'),
        job(5, 110, component='bogie'),
        job(6, 110, 1100, assigned_s=120, agent=1, component='coupler'),
        job(7, 50, 500, assigned_s=60, agent=1, component='wheelset'),
        job(8, 110, 150, assigned_s=120, agent=1, phase='asrs_outbound'),
    ]
    result = audit_window([], jobs, 100, 200, 1000, {1})
    counts = result['cross_line_counts']
    require(counts == {
        'window_agv_delivered': 1,
        'window_unverified_delivery': 1,
        'followup_agv_delivered': 1,
        'followup_unverified_delivery': 1,
        'outstanding': 2,
    })
    require(sum(counts.values()) == result['cross_line_created'] == 6)
    require(result['cross_line_released_in_window'] == 6)
    require(result['simulated_agv_delivery_pct'] == 100.0 * 2.0 / 6.0)
    require(result['simulated_agv_window_delivery_pct'] == 100.0 / 6.0)
    require(result['released_sublines'] == ['bogie', 'brake_valve', 'coupler', 'wheelset'])
    require(result['delivered_only_sublines'] == ['bogie'])
    require(result['followup_delivered_sublines'] == ['wheelset'])
    require(result['delivered_sublines'] == ['bogie', 'wheelset'])


def test_cross_line_validation_is_global() -> None:
    outside = {'released_s': 500, 'delivered_s': 600, 'assigned_s': 550, 'agent': 1}
    expect_value_error([], [job(1, **outside), job(1, **outside)])
    expect_value_error([], [job(1, math.nan, 600)])
    expect_value_error([], [job(1, math.inf, 600)])
    expect_value_error([], [job(1, 500, math.nan)])
    expect_value_error([], [job(1, 500, math.inf)])
    expect_value_error([], [job(1, 500, 499)])


def test_empty_window_has_no_fabricated_rates() -> None:
    result = audit_window([], [], 100, 200, 1000, {1})
    require(result['release_cohort'] == 0)
    require(sum(result['flow_3h_counts'].values()) == 0)
    for key in (
        'flow_3h_lower_pct',
        'flow_3h_upper_pct',
        'simulated_agv_delivery_pct',
        'simulated_agv_window_delivery_pct',
    ):
        require(result[key] is None, f'{key} must be None')


def test_window_validation_uses_explicit_exceptions() -> None:
    for args in ((-1, 200, 1000), (100, 100, 1000), (200, 100, 1000),
                 (100, 200, 199), (100, 200, math.inf), (100, 200, math.nan)):
        try:
            audit_window([], [], *args, {1})
        except ValueError:
            continue
        raise AssertionError(f'expected invalid window ValueError: {args!r}')


def test_benchmark_dry_run_does_not_overwrite_formal_json() -> None:
    formal_json = ROOT / 'docs' / 'research' / 'stage_g2_engineering_acceptance.json'
    before = formal_json.read_bytes() if formal_json.exists() else None
    with tempfile.TemporaryFile(mode='w+b') as out_buf:
        completed = subprocess.run(
            [
                sys.executable,
                '-B',
                'tools/benchmark_stage_g2_engineering_acceptance.py',
                '--dry-run-validate',
            ],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=out_buf,
            stderr=subprocess.STDOUT,
            close_fds=False,
            timeout=900,
            check=False,
        )
        out_buf.seek(0)
        output = out_buf.read().decode('utf-8', errors='replace')
    require(
        completed.returncode == 0,
        f'dry run failed\noutput:\n{output}',
    )
    after = formal_json.read_bytes() if formal_json.exists() else None
    require(after == before, 'dry run changed the formal acceptance JSON')
