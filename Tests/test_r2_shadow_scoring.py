"""Boundary and denominator checks independent of plant performance."""

from tools.benchmark_r2_bottleneck_shadow import (
    clock_stats,
    detect_onsets,
    match_events,
    summarize,
    top_alert,
)


def test_left_censoring_transient_and_last_confirmed_onset():
    depths = [1, 1, 2, 0, 1, 1, 0, 2, 1, 1, 1, 0, 1, 1]
    samples = [(index * 60, {'bay': (True, depth), 'closed': (False, 1)})
               for index, depth in enumerate(depths)]
    assert detect_onsets(samples) == [(420, 'bay')]


def test_one_to_one_same_station_strict_future_inclusive_horizon():
    result = match_events([(900, 'a'), (960, 'a'), (1020, 'b'), (3000, 'a')],
                          [(900, 'a'), (1800, 'a'), (1921, 'b'), (2300, 'a'), (3900, 'a')], 900, 3000)
    assert result['matches'] == [(900, 'a', 1800), (3000, 'a', 3900)]
    assert result['eligible_onsets'] == result['misses'] == 2
    assert result['hits'] == result['false_alarms'] == 2
    totals = summarize([result, match_events([], [(2400, 'b')], 900, 3000)])
    assert totals['median_lead_s'] == 900 and totals['precision_at_1'] == .5
    assert totals['miss_rate'] == 1 and totals['eligible_onsets'] == 3


def test_nulls_and_station_ties():
    assert top_alert({'b': .8, 'a': .8}, .8) == 'a'
    assert top_alert({'a': .799}, .8) is None
    empty = summarize([match_events([], [], 900, 3600)])
    for field in ('precision_at_1', 'false_alarm_fraction', 'miss_rate', 'median_lead_s'):
        assert empty[field] is None


def test_dual_clocks_do_not_drop_unfinished_or_late_arrivals():
    arrivals = clock_stats([(0, 10800), (1, 10802), (2, None), (3600, 3650)], 3600)
    starts = clock_stats([(50, 10800), (80, 10802), (None, None), (3610, 3650)], 3600)
    assert arrivals == dict(eligible=3, within_3h=1, unfinished=1, within_3h_share=1 / 3)
    assert starts == dict(eligible=2, within_3h=2, unfinished=0, within_3h_share=1)
    assert clock_stats([], 3600)['within_3h_share'] is None
