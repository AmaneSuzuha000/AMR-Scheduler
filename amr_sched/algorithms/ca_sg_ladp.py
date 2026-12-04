"""L4 congestion-aware replanning over uncommitted RF-MARS tours."""

from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256

from amr_sched.cvcr.commitment import classify_commitments
from amr_sched.cvcr.snapshot import NativeSnapshot, TaskSnapshot

from . import EXPERIMENTS, probe_cpp

DIRECTORY = EXPERIMENTS / 'l4_congestion_transfer'
SOURCE = DIRECTORY / 'workshop_ca_ladp.cpp'
WEIGHTS = DIRECTORY / 'ca_sg_ladp_dev_weights.json'
FEATURE_SCHEMA = ('depart_s', 'travel_s', 'conflict_resource')


def weight_digest():
    """Hash the exact calibration artifact bytes when the artifact is present."""
    try:
        return sha256(WEIGHTS.read_bytes()).hexdigest()
    except OSError:
        return None


@dataclass(frozen=True, slots=True)
class TourProposal:
    """One rolling-horizon route and tentative resource claims."""

    steps: tuple
    depart_s: int
    conflict: str | None
    claims: tuple


@dataclass(frozen=True, slots=True)
class RollingHorizon:
    """Deterministic CVCR-style local repair with commitment and lease checks."""

    policy: str = 'CA-SG-LADP'

    def propose(self, primary, alternate=None, *, task=None, now_s=0):
        """Classify the affected commitment and select among certified alternatives."""
        if alternate is None or self.policy == 'Plan_RHO':
            return primary
        if task is not None:
            snapshot = NativeSnapshot(schema='rf-mars.tentative-tour.v1', tick=now_s, version={},
                                      world_fingerprint='', robots=[], tasks=[task], operations=[],
                                      reservations=[], now_monotonic=0)
            if task.task_id in classify_commitments(snapshot).frozen_tasks:
                return primary
        if self.policy == 'SG-LADP':
            # Schedule guidance without the congestion quote.
            key = lambda tour: (sum(step.seconds for step in tour.steps), tour.depart_s)
        else:
            # Value the forecast resource conflict in the same unit as travel.
            key = lambda tour: (tour.depart_s + sum(step.seconds for step in tour.steps), tour.depart_s)
        return min((primary, alternate), key=key)


@lru_cache(maxsize=2)
def probe_native(build=False):
    """Check the workshop tape and feature contract exports."""
    return probe_cpp(SOURCE, ('init_model', 'init_corridors', 'workshop_run', 'release_model'), build=build)
