"""L6 upstream production order release and sequencing strategies for RF-MARS."""

from __future__ import annotations

from dataclasses import replace
from math import floor

from amr_sched.rf_mars.kitting_dag import DAY_S, Workload, make_workload

RELEASE_POLICIES = (
    'batch_10x',
    'batch_5x',
    'batch_5x_dense',
    'batch_2x',
    'uniform_1x',
    'paced_window_1x',
    'edd_spt_sequence',
)


def _balanced_lpt_spt_order(wagons):
    """Alternate heavy and light total-service wagons so subline peaks do not cluster."""
    ordered = sorted(
        wagons,
        key=lambda w: (w.disassembly_s + sum(w.service_s) + w.assembly_s, w.id),
    )
    res = []
    lo, hi = 0, len(ordered) - 1
    take_hi = True
    while lo <= hi:
        res.append(ordered[hi] if take_hi else ordered[lo])
        if take_hi:
            hi -= 1
        else:
            lo += 1
        take_hi = not take_hi
    return res


def build_release_workload(
    seed: int,
    *,
    policy: str = 'uniform_1x',
    daily_wagons: int = 50,
    days: int = 1,
    release_jitter_s: int = 60,
    disassembly_s: tuple[int, int, int] = (420, 720, 540),
    branch_service_s: tuple[tuple[int, int, int], ...] = (
        (1300, 2200, 1600),
        (1000, 1900, 1350),
        (800, 1450, 1050),
        (500, 1050, 750),
    ),
    assembly_s: tuple[int, int, int] = (540, 960, 720),
) -> Workload:
    """Construct a seeded Workload with fixed work content and configurable L6 release pacing.

    All policies draw the exact same seeded processing times per (day, slot) so scheduling
    comparisons isolate upstream release pacing and sequencing without altering G4 work content.
    """
    if policy not in RELEASE_POLICIES:
        raise ValueError(f'Unknown release policy: {policy!r}')
    if daily_wagons < 1 or days < 1:
        raise ValueError('daily_wagons and days must be positive')

    total = daily_wagons * days
    base = make_workload(
        seed,
        waves=total,
        wagons_per_wave=1,
        wave_period_s=1728,
        release_jitter_s=release_jitter_s,
        disassembly_s=disassembly_s,
        branch_service_s=branch_service_s,
        assembly_s=assembly_s,
    )

    wagons_out = []
    for day in range(days):
        day_offset = day * DAY_S
        day_slice = list(base.wagons[day * daily_wagons:(day + 1) * daily_wagons])

        if policy == 'batch_10x':
            wpw = 10
            period = DAY_S * wpw // daily_wagons
            times = [day_offset + (i // wpw) * period + (day_slice[i].release_s % max(1, release_jitter_s)) for i in range(daily_wagons)]
        elif policy == 'batch_5x':
            wpw = 5
            period = DAY_S * wpw // daily_wagons
            times = [day_offset + (i // wpw) * period + (day_slice[i].release_s % max(1, release_jitter_s)) for i in range(daily_wagons)]
        elif policy == 'batch_5x_dense':
            wpw = 5
            period = 7200
            times = [day_offset + (i // wpw) * period + (day_slice[i].release_s % max(1, release_jitter_s)) for i in range(daily_wagons)]
        elif policy == 'batch_2x':
            wpw = 2
            period = DAY_S * wpw // daily_wagons
            times = [day_offset + (i // wpw) * period + (day_slice[i].release_s % max(1, release_jitter_s)) for i in range(daily_wagons)]
        elif policy == 'paced_window_1x':
            window_span = DAY_S - 9000
            step = window_span / float(daily_wagons)
            times = [day_offset + int(floor(i * step)) for i in range(daily_wagons)]
        elif policy == 'edd_spt_sequence':
            window_span = DAY_S - 9000
            step = window_span / float(daily_wagons)
            day_slice = _balanced_lpt_spt_order(day_slice)
            times = [day_offset + int(floor(i * step)) for i in range(daily_wagons)]
        else:  # uniform_1x
            step = DAY_S / float(daily_wagons)
            times = [day_offset + int(floor(i * step)) for i in range(daily_wagons)]

        for slot_idx, (wagon_spec, rel_s) in enumerate(zip(day_slice, times)):
            # Preserve unique WagonSpec IDs across days while assigning target slot timestamps.
            wagons_out.append(replace(wagon_spec, release_s=int(rel_s)))

    wagons_out.sort(key=lambda w: (w.release_s, w.id))
    return Workload(tuple(wagons_out))
