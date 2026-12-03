"""RF-MARS S4 message schema. Intervals are half-open and use integer seconds."""
from dataclasses import dataclass
from math import isfinite

from amr_sched.rf_mars.hetero_fleet import CLASSES, PAYLOAD_UNITS
from amr_sched.rf_mars.schema import BRANCHES


def require(ok, message):
    if not ok:
        raise ValueError(message)


def ints(*values):
    require(all(type(v) is int and v >= 0 for v in values), 'expected nonnegative integer')


def key(value):
    require(type(value) is str and bool(value.strip()), 'expected nonempty resource ID')


@dataclass(frozen=True, slots=True)
class TaskRelease:
    move: int
    wagon: int | None
    branch: str
    phase: str
    origin: str
    destination: str
    released_s: int
    due_s: int
    payload: int

    def __post_init__(self):
        ints(self.move, self.released_s, self.due_s, self.payload)
        key(self.origin)
        key(self.destination)
        require(self.origin != self.destination and self.due_s >= self.released_s, 'route or time order')
        require(self.branch in BRANCHES and self.payload == PAYLOAD_UNITS[self.branch], 'recipe payload')
        require(self.phase in ('outbound', 'return', 'background'), 'unknown phase')
        require((self.wagon is None) == (self.phase == 'background'), 'wagon provenance')
        if self.wagon is not None:
            ints(self.wagon)


@dataclass(frozen=True, slots=True)
class RouteRequest:
    task: TaskRelease
    robot: int
    class_index: int
    home: str
    offered_s: int
    footprint: int

    def __post_init__(self):
        ints(self.robot, self.class_index, self.offered_s, self.footprint)
        key(self.home)
        require(type(self.task) is TaskRelease and self.offered_s >= self.task.released_s, 'stale task offer')
        require(self.class_index < len(CLASSES), 'unknown class')
        cls = CLASSES[self.class_index]
        require(cls.footprint == self.footprint and cls.permits(self.task.branch, self.task.payload), 'capability')


@dataclass(frozen=True, slots=True)
class Claim:
    resource: str
    begin_s: int
    end_s: int

    def __post_init__(self):
        key(self.resource)
        ints(self.begin_s, self.end_s)
        require(self.begin_s < self.end_s, 'empty claim')


@dataclass(frozen=True, slots=True)
class MotionGrant:
    request: RouteRequest
    generation: int
    issued_s: int
    nominal_handoff_s: int
    margin_s: int
    source: Claim
    target: Claim

    def __post_init__(self):
        ints(self.generation, self.issued_s, self.nominal_handoff_s, self.margin_s)
        require(type(self.request) is RouteRequest and self.issued_s >= self.request.offered_s, 'grant precedes request')
        require(type(self.source) is Claim and type(self.target) is Claim, 'claim type')
        require(self.source.resource != self.target.resource and self.issued_s <= self.source.begin_s
                < self.nominal_handoff_s and self.target.begin_s == self.nominal_handoff_s,
                'transfer geometry or time')
        latest = self.nominal_handoff_s + self.margin_s
        require(self.source.end_s >= latest and latest < self.target.end_s, 'uncovered handoff')


@dataclass(frozen=True, slots=True)
class MotionReceipt:
    grant: MotionGrant
    generation: int
    sample_age_s: float
    status: str
    ack_s: int

    def __post_init__(self):
        ints(self.generation, self.ack_s)
        require(type(self.grant) is MotionGrant and self.generation == self.grant.generation, 'stale generation')
        require(type(self.sample_age_s) in (int, float) and isfinite(self.sample_age_s)
                and self.sample_age_s >= 0, 'invalid sample age')
        require(self.status in ('clear', 'hold', 'overrun'), 'unknown receipt status')
        dt = self.ack_s - self.grant.nominal_handoff_s
        require(dt >= 0, 'early acknowledgement')
        require((self.status == 'overrun') == (dt > self.grant.margin_s), 'inconsistent window status')


@dataclass(frozen=True, slots=True)
class RouteReceipt:
    handoff: MotionReceipt
    unloaded_s: int
    home_clear_s: int

    def __post_init__(self):
        ints(self.unloaded_s, self.home_clear_s)
        require(type(self.handoff) is MotionReceipt and self.handoff.status == 'clear'
                and self.handoff.ack_s <= self.unloaded_s <= self.home_clear_s, 'uncleared route')


@dataclass(frozen=True, slots=True)
class DeliveryReceipt:
    route: RouteReceipt
    wagon: int | None
    branch: str
    phase: str
    delivered_s: int

    def __post_init__(self):
        ints(self.delivered_s)
        require(type(self.route) is RouteReceipt, 'unknown route receipt')
        task = self.route.handoff.grant.request.task
        require((self.wagon, self.branch, self.phase, self.delivered_s) ==
                (task.wagon, task.branch, task.phase, self.route.unloaded_s), 'receipt lineage')
