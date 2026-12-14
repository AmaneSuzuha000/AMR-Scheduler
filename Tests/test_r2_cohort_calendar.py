"""Unit tests for the P0.4 atomic cohort lease replacement transaction."""

from __future__ import annotations

import pytest

from amr_sched.reservation import ReservationTable
from amr_sched.unified_runtime.cohort_evacuation import (
    CohortReplaceError,
    begin_cohort_replace,
    clone_calendar,
    cohort_replace_transaction,
    commit_cohort_replace,
    rollback_cohort_replace,
)
from amr_sched.unified_runtime.rf_mars_engine import _Claim, _GuardedCalendar


def _calendar():
    return _GuardedCalendar((), {}, ReservationTable, follow_meta={}, follow_directions={})


def _lease(calendar, resource, start, end, owner):
    calendar.commit(((_Claim(resource, start, end, owner),), ()))


def _rows(calendar, resource):
    return [tuple(row) for row in calendar.bookings.get(resource, ())]


def test_clone_is_fully_isolated():
    live = _calendar()
    _lease(live, 'node:berth-1', 100, 200, 'carrier-1')
    clone = clone_calendar(live)
    assert clone.epoch == live.epoch
    _lease(clone, 'node:berth-1', 300, 400, 'carrier-9')
    assert _rows(live, 'node:berth-1') == [(100, 200, 'carrier-1')]
    assert _rows(clone, 'node:berth-1') == [(100, 200, 'carrier-1'), (300, 400, 'carrier-9')]


def test_begin_trims_cohort_future_leases_and_keeps_foreign_ones():
    live = _calendar()
    _lease(live, 'node:berth-1', 100, 400, 'carrier-1')
    _lease(live, 'node:berth-1', 500, 600, 'carrier-1')
    _lease(live, 'node:berth-2', 250, 260, 'carrier-2')
    token = begin_cohort_replace(live, ['carrier-1'], 300)
    staged = token.staged
    assert _rows(staged, 'node:berth-1') == [(100, 300, 'carrier-1')]
    assert _rows(staged, 'node:berth-2') == [(250, 260, 'carrier-2')]
    assert token.dropped == {'bookings': 1, 'follow_bookings': 0}
    # The live calendar is untouched while the cohort is staged.
    assert _rows(live, 'node:berth-1') == [(100, 400, 'carrier-1'), (500, 600, 'carrier-1')]
    assert _rows(live, 'node:berth-2') == [(250, 260, 'carrier-2')]
    assert live.epoch == token.epoch


def test_begin_rejects_empty_cohort_and_bad_cut():
    live = _calendar()
    with pytest.raises(CohortReplaceError):
        begin_cohort_replace(live, [], 0)
    with pytest.raises(CohortReplaceError):
        begin_cohort_replace(live, ['carrier-1'], 1.5)


def test_commit_publishes_shadow_in_one_epoch_step():
    live = _calendar()
    _lease(live, 'node:berth-1', 100, 400, 'carrier-1')
    _lease(live, 'node:berth-2', 100, 400, 'carrier-2')
    epoch0 = live.epoch
    token = begin_cohort_replace(live, ['carrier-1', 'carrier-2'], 200)
    _lease(token.staged, 'node:berth-1', 200, 260, 'carrier-1')
    _lease(token.staged, 'node:berth-2', 260, 320, 'carrier-2')
    record = commit_cohort_replace(live, token)
    assert live.epoch == epoch0 + 1
    assert record['epoch'] == live.epoch
    assert _rows(live, 'node:berth-1') == [(100, 200, 'carrier-1'), (200, 260, 'carrier-1')]
    assert _rows(live, 'node:berth-2') == [(100, 200, 'carrier-2'), (260, 320, 'carrier-2')]
    assert token.committed and token.closed
    # The backend table agrees with the canonical rows (no orphan reservations).
    from amr_sched.reservation import Interval

    assert not live.table.is_node_free('node:berth-1', Interval(210, 250), 1)


def test_commit_rejects_a_calendar_that_moved_and_keeps_every_lease():
    live = _calendar()
    _lease(live, 'node:berth-1', 100, 400, 'carrier-1')
    token = begin_cohort_replace(live, ['carrier-1'], 200)
    _lease(live, 'node:berth-2', 300, 340, 'carrier-7')
    before = dict(live.bookings)
    with pytest.raises(CohortReplaceError):
        commit_cohort_replace(live, token)
    assert dict(live.bookings) == before
    assert token.closed and not token.committed


def test_commit_rejects_a_quietly_mutated_cohort_lease():
    live = _calendar()
    _lease(live, 'node:berth-1', 100, 400, 'carrier-1')
    token = begin_cohort_replace(live, ['carrier-1'], 200)
    # Same epoch, different cohort lease: only the row snapshot can catch this.
    live.bookings['node:berth-1'] = [(100, 380, 'carrier-1')]
    with pytest.raises(CohortReplaceError):
        commit_cohort_replace(live, token)


def test_rollback_restores_the_exact_pre_transaction_lease_set():
    live = _calendar()
    _lease(live, 'node:berth-1', 100, 400, 'carrier-1')
    _lease(live, 'node:berth-2', 120, 180, 'carrier-2')
    before = {resource: list(rows) for resource, rows in live.bookings.items()}
    epoch0 = live.epoch
    token = begin_cohort_replace(live, ['carrier-1'], 150)
    saved = rollback_cohort_replace(live, token)
    assert {resource: list(rows) for resource, rows in live.bookings.items()} == before
    assert live.epoch == epoch0
    assert saved['bookings']['node:berth-1'] == [(100, 400, 'carrier-1')]
    # Idempotent second rollback is a no-op.
    assert rollback_cohort_replace(live, token) == {}


def test_context_manager_commits_on_success_and_rolls_back_on_error():
    live = _calendar()
    _lease(live, 'node:berth-1', 100, 400, 'carrier-1')
    epoch0 = live.epoch
    with cohort_replace_transaction(live, ['carrier-1'], 200) as token:
        _lease(token.staged, 'node:berth-1', 200, 250, 'carrier-1')
    assert live.epoch == epoch0 + 1
    assert _rows(live, 'node:berth-1') == [(100, 200, 'carrier-1'), (200, 250, 'carrier-1')]

    epoch1 = live.epoch
    with pytest.raises(RuntimeError):
        with cohort_replace_transaction(live, ['carrier-1'], 240) as token:
            _lease(token.staged, 'node:berth-1', 240, 250, 'carrier-1')
            raise RuntimeError('planning failed')
    assert live.epoch == epoch1
    assert _rows(live, 'node:berth-1') == [(100, 200, 'carrier-1'), (200, 250, 'carrier-1')]


def test_follow_layer_is_dropped_only_after_the_cut():
    live = _calendar()
    live.follow_meta['lane:corridor-a'] = {'group_id': 'G1', 'headway_s': 20, 'capacity': 3}
    live.commit(((), (('lane:corridor-a', 'G1', 1, 20, 100, 260, 'carrier-1'),)))
    live.commit(((), (('lane:corridor-a', 'G1', 1, 20, 400, 460, 'carrier-1'),)))
    token = begin_cohort_replace(live, ['carrier-1'], 300)
    assert list(token.staged.follow_bookings['lane:corridor-a']) == [
        (100, 260, 1, 'carrier-1', 20, 3),
    ]
    assert token.dropped['follow_bookings'] == 2
