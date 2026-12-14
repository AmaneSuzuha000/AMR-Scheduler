"""Atomic cohort lease replacement for reverse-corridor evacuation (R2 P0.4).

``_GuardedCalendar`` releases one owner's forward leases at a time
(``release_tail`` / ``release_future``), which is safe for a single carrier but
leaves a window when *several* carriers must be re-planned together: once the
old leases of the first carrier are gone, a failure while planning the second
carrier would leave the first one unleased (a "safety gap") or, worse, commit a
pair of mutually overlapping tails.

This module stages the whole cohort on a *shadow* copy of the calendar:

* ``begin_cohort_replace`` clones the calendar, drops every cohort lease that
  starts at or after ``cut_s`` (keeping the tail of any traversal that is
  already under way), and returns a token holding that shadow.
* Callers plan and ``commit`` the new tours against the shadow.  Nothing is
  published: the live calendar is untouched, and every non-cohort lease,
  obstruction closure and intra-cohort ordering is validated by the normal
  ``plan``/``verify_guarded_trajectory`` path against the shadow.
* ``commit_cohort_replace`` re-verifies that the live calendar has not moved
  since the token was opened and adopts the shadow in one ``epoch += 1`` step.
* ``rollback_cohort_replace`` throws the shadow away.  Because nothing was ever
  released on the live calendar, rollback cannot leave a half-open safety gap.

The transaction never weakens the ``safe_wait`` / ``MAX_DOCK_HOLD_S`` contract:
reverse motion is expressed with the ordinary ``(lane, from, to)`` direction
keys, which already carry ``-1`` for the reverse orientation of a one-way edge,
so opposing/headway exclusion applies exactly as for forward traffic.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence


class CohortReplaceError(RuntimeError):
    """Raised when a cohort replacement cannot be staged or committed atomically."""


@dataclass
class CohortReplaceToken:
    """Handle for one atomic cohort lease replacement."""

    owners: tuple[str, ...]
    cut_s: int
    epoch: int
    staged: Any
    snapshot: tuple[dict[str, list[tuple]], dict[str, list[tuple]]] = field(default_factory=tuple)
    dropped: dict[str, int] = field(default_factory=dict)
    closed: bool = False
    committed: bool = False

    @property
    def live(self) -> bool:
        return not self.closed


def _owner_rows(layer: Mapping[str, Sequence[tuple]], owner_index: int, owners: frozenset[str]):
    """Yield ``(resource, row)`` for the given owners in one calendar layer."""
    for resource, rows in layer.items():
        for row in rows:
            if row[owner_index] in owners:
                yield resource, row


def _snapshot(layer: Mapping[str, Sequence[tuple]], owner_index: int, owners: frozenset[str]):
    return {resource: list(rows) for resource, rows in (
        (resource, [row for row in rows if row[owner_index] in owners])
        for resource, rows in layer.items()
    ) if rows}


def clone_calendar(calendar):
    """Return an isolated copy of ``calendar`` sharing locks, closures and backend type."""
    clone = type(calendar)(
        (),
        calendar.locks,
        calendar.table_type,
        follow_meta=calendar.follow_meta,
        follow_directions=calendar.follow_directions,
    )
    clone.closures = defaultdict(list, {key: list(rows) for key, rows in calendar.closures.items()})
    clone.closure_exempt = calendar.closure_exempt
    clone.audit_exclusive = calendar.audit_exclusive
    clone.exclusive_violations = calendar.exclusive_violations
    clone.bookings = defaultdict(list, {key: list(rows) for key, rows in calendar.bookings.items()})
    clone.follow_bookings = defaultdict(list, {
        key: list(rows) for key, rows in calendar.follow_bookings.items()
    })
    # ``restore`` rebuilds the reservation backend from the canonical rows and
    # bumps its own epoch; the shadow must start life on the live epoch.
    clone.restore(clone.bookings, clone.follow_bookings)
    clone.epoch = calendar.epoch
    return clone


def _trim_layer(layer, owner_index: int, owners: frozenset[str], cut_s: int, truncate: bool):
    """Drop cohort rows starting at/after ``cut_s``; optionally trim a running row's tail."""
    dropped = 0
    for resource in list(layer):
        kept = []
        for row in layer[resource]:
            if row[owner_index] not in owners:
                kept.append(row)
                continue
            start, end = row[0], row[1]
            if start >= cut_s:
                dropped += 1
                continue
            if truncate and end > cut_s:
                row = (start, cut_s, *row[2:])
            kept.append(row)
        if kept:
            layer[resource] = kept
        else:
            del layer[resource]
    return dropped


def begin_cohort_replace(calendar, owners: Iterable[str], cut_s: int) -> CohortReplaceToken:
    """Open an atomic replacement transaction for ``owners`` from ``cut_s`` onwards."""
    cohort = tuple(dict.fromkeys(str(owner) for owner in owners))
    if not cohort:
        raise CohortReplaceError('empty cohort')
    if not isinstance(cut_s, int) or isinstance(cut_s, bool):
        raise CohortReplaceError('cut_s must be an integer second')
    cohort_set = frozenset(cohort)
    staged = clone_calendar(calendar)
    snapshot = (
        _snapshot(calendar.bookings, 2, cohort_set),
        _snapshot(calendar.follow_bookings, 3, cohort_set),
    )
    dropped = {
        'bookings': _trim_layer(staged.bookings, 2, cohort_set, cut_s, truncate=True),
        'follow_bookings': _trim_layer(staged.follow_bookings, 3, cohort_set, cut_s, truncate=False),
    }
    # Rebuild the shadow backend from the trimmed canonical rows, then re-pin the
    # shadow epoch so callers validate against the live epoch.
    staged.restore(staged.bookings, staged.follow_bookings)
    staged.epoch = calendar.epoch
    return CohortReplaceToken(
        owners=cohort, cut_s=cut_s, epoch=calendar.epoch, staged=staged,
        snapshot=snapshot, dropped=dropped,
    )


def _live_unchanged(calendar, token: CohortReplaceToken) -> bool:
    cohort_set = frozenset(token.owners)
    return token.snapshot == (
        _snapshot(calendar.bookings, 2, cohort_set),
        _snapshot(calendar.follow_bookings, 3, cohort_set),
    )


def commit_cohort_replace(calendar, token: CohortReplaceToken) -> dict[str, Any]:
    """Adopt the staged cohort plan atomically, or raise without touching the live calendar."""
    if token.closed:
        raise CohortReplaceError('cohort transaction already closed')
    # Prepare the complete backend before checking the publication frontier.
    prepared = clone_calendar(token.staged)
    if calendar.epoch != token.epoch or not _live_unchanged(calendar, token):
        rollback_cohort_replace(calendar, token)
        raise CohortReplaceError('cohort leases changed while the replacement was staged')
    calendar.bookings = prepared.bookings
    calendar.follow_bookings = prepared.follow_bookings
    calendar.table = prepared.table
    calendar.epoch += 1
    token.closed = True
    token.committed = True
    return {
        'epoch': calendar.epoch,
        'owners': token.owners,
        'cut_s': token.cut_s,
        'bookings': sum(len(rows) for rows in calendar.bookings.values()),
        'follow_bookings': sum(len(rows) for rows in calendar.follow_bookings.values()),
        'dropped': dict(token.dropped),
    }


def rollback_cohort_replace(calendar, token: CohortReplaceToken) -> dict[str, Any]:
    """Discard the staged plan; the live calendar was never mutated."""
    if not token.closed:
        saved = {
            'bookings': {key: list(rows) for key, rows in token.snapshot[0].items()},
            'follow_bookings': {key: list(rows) for key, rows in token.snapshot[1].items()},
        }
        token.closed = True
        token.staged = None
        return saved
    return {}


class cohort_replace_transaction:
    """Context manager wrapper: commit on clean exit, roll back otherwise."""

    def __init__(self, calendar, owners, cut_s):
        self.calendar = calendar
        self.owners = owners
        self.cut_s = cut_s
        self.token: CohortReplaceToken | None = None

    def __enter__(self) -> CohortReplaceToken:
        self.token = begin_cohort_replace(self.calendar, self.owners, self.cut_s)
        return self.token

    def __exit__(self, exc_type, exc, tb) -> bool:
        assert self.token is not None
        if exc_type is None:
            commit_cohort_replace(self.calendar, self.token)
        else:
            rollback_cohort_replace(self.calendar, self.token)
        return False
