"""Logical event ordering with checkpointable time and sequence cursors."""

from collections.abc import Callable
from dataclasses import dataclass, field
from heapq import heapify, heappop, heappush
from math import isfinite
from time import monotonic

from .models import freeze


@dataclass(frozen=True, order=True, slots=True)
class ScheduledEvent:
    """One queued event ordered by simulation time and submission sequence."""

    sim_time_s: float
    seq: int
    event_type: str = field(compare=False)
    payload: object = field(default=None, compare=False)

    @property
    def time_s(self) -> float:
        """Return the event time using the original clock field name."""
        return self.sim_time_s

    @property
    def sequence(self) -> int:
        """Return the sequence using the original clock field name."""
        return self.seq

    @property
    def kind(self) -> str:
        """Return the event type using the original clock field name."""
        return self.event_type


ScheduledInput = ScheduledEvent


@dataclass(frozen=True, slots=True)
class ClockCheckpoint:
    """Logical frontier, sequence cursor, and last sampled wall time."""

    now_s: float
    next_sequence: int
    pending: tuple[ScheduledEvent, ...]
    last_wall_s: float | None


class VirtualClock:
    """Manage logical time and event order independently of wall time."""

    def __init__(self, wall_clock: Callable[[], float] | None = monotonic) -> None:
        """Start at logical time zero with an empty frontier."""
        self._now_s = 0.0
        self._next_sequence = 0
        self._pending: list[ScheduledEvent] = []
        self._wall_clock = wall_clock
        self._last_wall_s: float | None = None

    @property
    def sim_time_s(self) -> float:
        """Return the committed simulation time in seconds."""
        return self._now_s

    @property
    def now_s(self) -> float:
        """Return the committed simulation time using the original clock name."""
        return self.sim_time_s

    @property
    def next_sequence(self) -> int:
        """Return the sequence that will be assigned to the next queued event."""
        return self._next_sequence

    def validate_target(self, time_s: float) -> None:
        """Reject nonfinite and backward logical times."""
        if not isfinite(time_s) or time_s < self._now_s:
            raise ValueError("Logical time must be finite and monotonic")

    def advance_to(self, target_s: float) -> None:
        """Set the logical clock to a target at or after the current time."""
        self.validate_target(target_s)
        self._now_s = target_s

    def schedule(self, sim_time_s: float, event_type: str, payload: object = None) -> int:
        """Queue an event at or after the current time and return its sequence."""
        self.validate_target(sim_time_s)
        seq = self._next_sequence
        heappush(self._pending, ScheduledEvent(sim_time_s, seq, event_type, freeze(payload)))
        self._next_sequence += 1
        return seq

    def peek_next_time(self) -> float | None:
        """Return the earliest queued event time, if any."""
        return self._pending[0].sim_time_s if self._pending else None

    @property
    def frontier(self) -> float | None:
        """Return the earliest queued event time using the original clock name."""
        return self.peek_next_time()

    def pop_due(self, target_s: float) -> tuple[ScheduledEvent, ...]:
        """Remove events through the inclusive target while leaving time unchanged."""
        if not isfinite(target_s) or target_s < 0:
            raise ValueError("Event cutoff must be finite and nonnegative")
        due = []
        while self._pending and self._pending[0].sim_time_s <= target_s:
            due.append(heappop(self._pending))
        return tuple(due)

    def advance(self, time_s: float) -> tuple[ScheduledEvent, ...]:
        """Advance through the target and remove due events in stable order."""
        self.advance_to(time_s)
        return self.pop_due(time_s)

    def wall_time(self) -> float | None:
        """Sample the configured monotonic wall source, if available."""
        if self._wall_clock is None:
            return None
        value = self._wall_clock()
        if not isfinite(value) or (self._last_wall_s is not None and value < self._last_wall_s):
            raise ValueError("Wall time must be finite and monotonic")
        self._last_wall_s = value
        return value

    def paced_target(self, sim_anchor_s: float, wall_anchor_s: float, *, rate: float = 1.0) -> float:
        """Convert elapsed wall seconds to a logical target for the live caller."""
        if (not isfinite(sim_anchor_s) or sim_anchor_s < 0 or not isfinite(wall_anchor_s)
                or not isfinite(rate) or rate <= 0):
            raise ValueError("Live pacing requires finite anchors and a positive rate")
        wall_time_s = self.wall_time()
        if wall_time_s is None or wall_time_s < wall_anchor_s:
            raise ValueError("Live pacing requires a wall sample at or after its anchor")
        target = max(self._now_s, sim_anchor_s + (wall_time_s - wall_anchor_s) * rate)
        self.validate_target(target)
        return target

    def checkpoint(self) -> ClockCheckpoint:
        """Capture the pending events in deterministic order."""
        return ClockCheckpoint(self._now_s, self._next_sequence,
                               tuple(sorted(self._pending)), self._last_wall_s)

    def restore(self, state: ClockCheckpoint) -> None:
        """Restore a checkpoint and retain the configured wall source."""
        pending = list(state.pending)
        heapify(pending)
        self._now_s = state.now_s
        self._next_sequence = state.next_sequence
        self._pending = pending
        self._last_wall_s = state.last_wall_s
