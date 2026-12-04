"""L3 DETA admission over a time-stamped, capability-filtered candidate graph."""

import ctypes as ct
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from scipy.optimize import linear_sum_assignment

from . import EXPERIMENTS, probe_cpp

SOURCE = EXPERIMENTS / 'l3_pristine_adaptive' / 'live_v9.cpp'


@dataclass(frozen=True, slots=True)
class RouteRequest:
    """An uncommitted job and carrier match for route planning."""

    job_id: int | str
    carrier_id: int | str


@dataclass(frozen=True, slots=True)
class DETA:
    """Maximize useful admissions with aging before route cost and stable ties."""

    waiting_s: int = 120

    def propose(self, now_s, jobs, carriers, costs):
        """Rank aged releases first, then due dates and stable job and carrier IDs.

        Only feasible pairs participate. The aging threshold promotes service when
        capacity becomes available. It cannot bound waits during overload or faults.
        """
        jobs = sorted((job for job in jobs if job.released_s <= now_s), key=lambda job: (
            (0, job.released_s, job.due_s, job.id) if now_s - job.released_s >= self.waiting_s
            else (1, job.due_s, job.released_s, job.id)))
        carriers = sorted(carriers, key=lambda carrier: carrier.id)
        candidates = [(i, j, costs[carrier.id, job.id])
                      for i, carrier in enumerate(carriers) for j, job in enumerate(jobs)
                      if (carrier.id, job.id) in costs]
        if not candidates:
            return ()
        rows_count, columns_count = len(carriers), len(jobs)
        # Sorted rows and columns also give the deterministic solver stable ties.
        age_unit = (1 + max(cost for _, _, cost in candidates)) * (rows_count + 1)
        unassigned = age_unit * (columns_count + 1) * (rows_count + 1)
        matrix = np.full((rows_count, columns_count + rows_count), 2 * unassigned, dtype=np.int64)
        matrix[:, columns_count:] = unassigned
        for i, j, cost in candidates:
            matrix[i, j] = j * age_unit + cost
        rows, columns = linear_sum_assignment(matrix)
        return tuple(RouteRequest(jobs[j].id, carriers[i].id)
                     for j, i in sorted(zip(columns, rows)) if matrix[i, j] < unassigned)


def _native_check(dll):
    """Run the native experiment's embedded DETA checks."""
    checks = dll.live_v9_checks
    checks.argtypes, checks.restype = [], ct.c_int
    return checks() > 0


@lru_cache(maxsize=2)
def probe_native(build=False):
    """Probe the seeded tape ABI and run its exported self-checks when built."""
    return probe_cpp(SOURCE, ('live_v9', 'live_stat_count', 'live_v9_checks'), build=build, check=_native_check)
