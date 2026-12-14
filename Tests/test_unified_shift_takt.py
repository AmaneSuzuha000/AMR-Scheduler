"""Verify calendar-overlap accounting, DAG bounds and queue-aware feasibility (G6)."""

import pytest

from amr_sched.rf_mars.kitting_dag import KITTING_PREDECESSORS, WagonSpec, WagonState, Workload, kpis
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import BayQueue, RFMarsEngine, ShiftCalendar, aggregate, critical_path, wagon_slack


@pytest.mark.parametrize('hours', [8, 16, 20, 24])
def test_open_capacity_and_wagon_kpis_reconcile_across_shift_boundaries(hours):
    """Clip intervals by epoch, midnight, shift close and the report boundary."""
    h, epoch = 3600, 120
    shift = ShiftCalendar.preset(hours, epoch_s=epoch)
    start, end = epoch + (hours - 1) * h, epoch + 26 * h
    completion_times = (start + 1, epoch + hours * h, epoch + 25 * h, end)
    wagons = [WagonState(WagonSpec(i, 0, 1, (1,) * 4, 1), completed_s=t)
              for i, t in enumerate(completion_times)]
    busy = ((start - h, epoch + (hours + 1) * h), (epoch + 25 * h, end + h))
    result = aggregate(shift, start, end, completions=completion_times, busy_intervals=busy, capacity=2, target=6)
    assert result.working_hours == 3
    assert result.in_shift_completions == (3 if hours == 24 else 2)
    assert result.throughput_per_working_hour == result.in_shift_completions / 3
    assert result.available_bay_hours == 6
    assert result.busy_bay_hours == (3 if hours == 24 else 2)
    assert result.idle_bay_hours == 6 - result.busy_bay_hours
    assert result.utilization == result.busy_bay_hours / 6
    assert result.takt_s_per_wagon == 1800
    assert kpis(wagons, end) == kpis(wagons, end, shift_calendar=None)
    assert kpis(wagons, end)['daily_wagon_throughput'] is None
    revised = kpis(iter(wagons), end, shift_calendar=shift, busy_intervals=busy, capacity=2, target=6)
    assert revised['daily_target_wagons'] == 6
    assert revised['daily_wagon_throughput'] == result.in_shift_completions
    working_s = (hours + 2) * h + (epoch if hours == 24 else 0)
    assert revised['shift']['working_hours'] == working_s / h
    assert revised['shift']['takt_s_per_wagon'] == working_s / 6


def test_zero_denominators_remain_undefined():
    """A closed or empty interval is not evidence of a zero production rate."""
    closed = aggregate(ShiftCalendar.preset(8), 8 * 3600, 9 * 3600)
    assert closed.working_hours == closed.idle_bay_hours == closed.in_shift_completions == 0
    assert closed.throughput_per_working_hour is closed.utilization is closed.takt_s_per_wagon is None
    assert kpis([], 0, shift_calendar=ShiftCalendar.preset(8), target=0)['daily_target_met'] is None


def test_four_branch_join_uses_maximum_path_including_handling():
    """The longest branch, not the sum of parallel work, constrains assembly."""
    durations = dict.fromkeys(KITTING_PREDECESSORS, 10)
    durations['wheelset.service'] = 40
    result = critical_path(KITTING_PREDECESSORS, durations)
    assert result.lower_bound_s == 80
    assert result.path == ('disassembly', 'wheelset.outbound', 'wheelset.service', 'wheelset.return', 'assembly')


def test_queue_can_turn_positive_raw_slack_into_negative_shift_aware_slack():
    """Choose the earliest eligible bay after queued work and an overnight closure."""
    shift = ShiftCalendar.preset(8)
    closing = 8 * 3600
    args = dict(due_s=closing + 250, arrival_s=closing - 150, service_s=45, downstream_s=40,
                now_s=closing - 200)
    bays = (BayQueue('occupied', closing - 180, 160), BayQueue('earliest', closing - 100, 80))
    result = wagon_slack(shift, 'w-1', 'assembly', bays=bays, **args)
    assert result.bay_id == 'earliest' and result.queued_work_s == 80 and result.start_s == closing - 20
    assert result.finish_s == 86_400 + 65
    assert result.slack_s == args['due_s'] - result.finish_s < 0 and result.feasibility_risk
    assert not wagon_slack(shift, 'w-1', 'assembly', bays=(BayQueue('free', args['now_s']),), **args).feasibility_risk
    assert wagon_slack(shift, 'w-1', 'assembly', bays=(), **args) is None


def test_engine_release_and_work_use_the_same_calendar_as_kpis():
    """Actual work resumes after the closure; closed-shift releases wait at the gate."""
    close = 8 * 3600
    wagons = (WagonSpec(0, close - 5, 10, (5,) * 4, 5), WagonSpec(1, close + 1, 10, (5,) * 4, 5))
    engine = RFMarsEngine(workload=Workload(wagons), config=RunConfig(horizon_s=86_420),
                          shift_calendar=ShiftCalendar.preset(8), reservation_backend='python_fallback')
    closed = engine.step_to(close + 10)
    assert len(closed['wagons']) == 1 and closed['wagons'][0]['disassembly_end_s'] is None
    assert closed['shift']['busy_bay_hours'] == 5 / 3600
    opened = engine.run()
    assert opened['wagons'][0]['disassembly_end_s'] == 86_405
    assert opened['wagons'][1]['spec']['release_s'] == 86_400
