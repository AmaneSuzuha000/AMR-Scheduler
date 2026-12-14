"""Wagon releases, four-branch kitting state and exactly reconciled KPI accounting."""

from dataclasses import asdict, dataclass, field
from fractions import Fraction
import random
from statistics import mean
from types import MappingProxyType

from .schema import BRANCHES

DAY_S = 86_400
TURNAROUND_TARGET_S = 10_800
DAILY_TARGET_WAGONS = 50
KITTING_PREDECESSORS = MappingProxyType({
    "disassembly": (),
    **{f"{k}.outbound": ("disassembly",) for k in BRANCHES},
    **{f"{k}.service": (f"{k}.outbound",) for k in BRANCHES},
    **{f"{k}.return": (f"{k}.service",) for k in BRANCHES},
    "assembly": tuple(f"{k}.return" for k in BRANCHES),
})


@dataclass(frozen=True)
class WagonSpec:
    id: int
    release_s: int
    disassembly_s: int
    service_s: tuple[int, ...]
    assembly_s: int

    def __post_init__(self):
        if (self.id < 0 or self.release_s < 0 or len(self.service_s) != len(BRANCHES)
                or min(self.disassembly_s, self.assembly_s, *self.service_s) < 1):
            raise ValueError("Wagon requires a nonnegative ID/release and four positive branch dwells")


@dataclass(frozen=True)
class BackgroundMove:
    id: int
    release_s: int
    component: str
    outbound: bool
    facility_index: int

    def __post_init__(self):
        if min(self.id, self.release_s, self.facility_index) < 0 or self.component not in BRANCHES:
            raise ValueError("Invalid background move")


@dataclass(frozen=True)
class Workload:
    wagons: tuple[WagonSpec, ...]
    background: tuple[BackgroundMove, ...] = ()

    def __post_init__(self):
        if len({wagon.id for wagon in self.wagons}) != len(self.wagons):
            raise ValueError("Wagon IDs must be unique")
        if len({move.id for move in self.background}) != len(self.background):
            raise ValueError("Background move IDs must be unique")


def make_workload(seed: int, *, waves: int = 6, wagons_per_wave: int = 12,
                  wave_period_s: int = 10_800, release_jitter_s: int = 180,
                  disassembly_s: tuple[int, int, int] = (420, 720, 540),
                  branch_service_s: tuple[tuple[int, int, int], ...] = (
                      (1300, 2200, 1600), (1000, 1900, 1350), (800, 1450, 1050), (500, 1050, 750)),
                  assembly_s: tuple[int, int, int] = (540, 960, 720)) -> Workload:
    """Each tuple gives the minimum, maximum and mode in seconds (triangular draws)."""
    bounds = (disassembly_s, *branch_service_s, assembly_s)
    if (min(waves, wagons_per_wave, wave_period_s) < 1 or release_jitter_s < 0
            or len(branch_service_s) != 4 or any(not 1 <= lo <= mode <= hi for lo, hi, mode in bounds)):
        raise ValueError("Invalid workload distribution")
    rng = random.Random(seed)

    def draw(bounds):
        return round(rng.triangular(*bounds))

    return Workload(tuple(WagonSpec(
        wave * wagons_per_wave + order, wave * wave_period_s + rng.randint(0, release_jitter_s),
        draw(disassembly_s), tuple(draw(b) for b in branch_service_s), draw(assembly_s),
    ) for wave in range(waves) for order in range(wagons_per_wave)))


@dataclass
class BranchState:
    outbound_arrival_s: int | None = None
    service_start_s: int | None = None
    service_end_s: int | None = None
    returned_s: int | None = None


@dataclass
class WagonState:
    spec: WagonSpec
    disassembly_start_s: int | None = None
    disassembly_end_s: int | None = None
    branches: dict[str, BranchState] = field(default_factory=lambda: {k: BranchState() for k in BRANCHES})
    assembly_start_s: int | None = None
    completed_s: int | None = None

    def joined_s(self) -> int | None:
        returns = [branch.returned_s for branch in self.branches.values()]
        return None if None in returns else max(returns)

    def start_assembly(self, now: int) -> None:
        joined = self.joined_s()
        if joined is None or now < joined or self.assembly_start_s is not None:
            raise ValueError("Assembly requires all four returns and can start only once")
        self.assembly_start_s = now

    def kitting_wait_s(self) -> int | None:
        if self.assembly_start_s is None:
            return None
        return self.assembly_start_s - min(b.returned_s for b in self.branches.values())

    def precedence_violations(self) -> int:
        def violation(before, after):
            return int(after is not None and (before is None or after < before))

        violations = violation(self.spec.release_s, self.disassembly_start_s)
        violations += violation(self.disassembly_start_s, self.disassembly_end_s)
        for branch in self.branches.values():
            violations += violation(self.disassembly_end_s, branch.outbound_arrival_s)
            violations += violation(branch.outbound_arrival_s, branch.service_start_s)
            violations += violation(branch.service_start_s, branch.service_end_s)
            violations += violation(branch.service_end_s, branch.returned_s)
        violations += violation(self.joined_s(), self.assembly_start_s)
        return violations + violation(self.assembly_start_s, self.completed_s)


def little_law(wagons: list[WagonState], start_s: int, end_s: int) -> dict:
    """Window identity including left and right boundary exposure, using exact fractions."""
    if not 0 <= start_s < end_s:
        raise ValueError("Little's Law requires a positive window")
    cohort = [w for w in wagons if w.spec.release_s < end_s
              and (w.completed_s is None or w.completed_s > start_s)]
    area = sum(min(end_s, w.completed_s if w.completed_s is not None else end_s)
               - max(start_s, w.spec.release_s) for w in cohort)
    interior = [w for w in cohort if w.spec.release_s >= start_s
                and w.completed_s is not None and w.completed_s <= end_s]
    complete_area = sum(w.completed_s - w.spec.release_s for w in interior)
    span = end_s - start_s
    exposure_rate = Fraction(len(cohort), span)
    mean_exposure = Fraction(area, len(cohort)) if cohort else Fraction(0)
    average_wip = Fraction(area, span)
    complete_rate = Fraction(len(interior), span)
    complete_mean = Fraction(complete_area, len(interior)) if interior else Fraction(0)
    boundary = Fraction(area - complete_area, span)
    return {
        "start_s": start_s, "end_s": end_s, "wagon_seconds": area,
        "cohort_with_exposure": len(cohort), "fully_observed_cohort": len(interior),
        "left_boundary_wagons": sum(w.spec.release_s < start_s for w in cohort),
        "right_boundary_wagons": sum(w.completed_s is None or w.completed_s > end_s for w in cohort),
        "average_wip": float(average_wip), "average_wip_exact": str(average_wip),
        "exposure_cohort_per_h": float(exposure_rate * 3600), "mean_exposure_s": float(mean_exposure),
        "exposure_product_exact": str(exposure_rate * mean_exposure),
        "complete_rate_per_h": float(complete_rate * 3600),
        "complete_mean_turnaround_s": float(complete_mean) if interior else None,
        "complete_product_exact": str(complete_rate * complete_mean),
        "boundary_wagon_seconds": area - complete_area, "boundary_wip_exact": str(boundary),
        "exact_residual": str(average_wip - complete_rate * complete_mean - boundary),
    }


def calendar_kpis(wagons, calendar, start_s, end_s, *, busy_intervals=(), capacity=0,
                  target=DAILY_TARGET_WAGONS):
    """Aggregate wagon completions and attributed bay use over open shift intervals."""
    from amr_sched.unified_runtime.shift_takt import aggregate

    return aggregate(calendar, start_s, end_s,
                     completions=(w.completed_s for w in wagons if w.completed_s is not None),
                     busy_intervals=busy_intervals, capacity=capacity, target=target)


def kpis(wagons: list[WagonState], horizon_s: int, *, shift_calendar=None,
         busy_intervals=(), capacity=0, target=DAILY_TARGET_WAGONS) -> dict:
    """Return legacy wagon KPIs and optional open-shift capacity accounting."""
    if shift_calendar is not None:
        wagons = tuple(wagons)
        shift = asdict(calendar_kpis(wagons, shift_calendar, 0, horizon_s,
                                     busy_intervals=busy_intervals, capacity=capacity, target=target))
        legacy = kpis(wagons, horizon_s) if horizon_s > 0 else {"throughput_rate_per_24h": None}
        return {**legacy, "shift": shift, "daily_wagon_throughput": shift["in_shift_completions"],
                "daily_target_wagons": target,
                "daily_target_met": shift["in_shift_completions"] >= target if target else None}
    observed = [w for w in wagons if w.spec.release_s < horizon_s]
    finished = [w for w in observed if w.completed_s is not None and w.completed_s <= horizon_s]
    matured = [w for w in observed if w.spec.release_s + TURNAROUND_TARGET_S <= horizon_s]
    on_time = sum(w.completed_s is not None and w.completed_s <= w.spec.release_s + TURNAROUND_TARGET_S
                  for w in matured)
    waits = [w.kitting_wait_s() for w in observed if w.assembly_start_s is not None]
    turns = [w.completed_s - w.spec.release_s for w in finished]
    target_wip = Fraction(DAILY_TARGET_WAGONS, 24) * Fraction(TURNAROUND_TARGET_S, 3600)
    return {
        "arrived_wagons": len(observed), "completed_wagons": len(finished),
        "unfinished_wagons": len(observed) - len(finished), "deadline_eligible": len(matured),
        "turnaround_target_s": TURNAROUND_TARGET_S, "within_3h_wagons": on_time,
        "within_3h_rate": on_time / len(matured) if matured else None,
        "mean_completed_turnaround_s": mean(turns) if turns else None,
        "daily_wagon_throughput": len(finished) if horizon_s == DAY_S else None,
        "throughput_rate_per_24h": len(finished) * DAY_S / horizon_s,
        "daily_target_wagons": DAILY_TARGET_WAGONS,
        "daily_target_met": len(finished) >= DAILY_TARGET_WAGONS if horizon_s == DAY_S else None,
        "kitting_wait_observations": len(waits), "mean_kitting_wait_s": mean(waits) if waits else None,
        "max_kitting_wait_s": max(waits) if waits else None,
        "target_steady_state_wip": float(target_wip),
        "little_law": little_law(observed, 0, horizon_s),
    }


def multiday_steady_state_kpis(
    wagons: list[WagonState] | tuple[WagonState, ...],
    *,
    day_s: int = DAY_S,
    total_days: int = 3,
    warmup_days: int = 1,
    target_s: int = TURNAROUND_TARGET_S,
) -> dict:
    """Measure per-day cold-start vs steady-state throughput, uncensored <=3h rate, and WIP drift."""
    if total_days < 2 or not 0 <= warmup_days < total_days:
        raise ValueError("total_days >= 2 and 0 <= warmup_days < total_days required")
    horizon_s = total_days * day_s
    day_completions = [
        sum(
            1
            for w in wagons
            if w.completed_s is not None and d * day_s <= w.completed_s < (d + 1) * day_s
        )
        for d in range(total_days)
    ]
    steady_days = day_completions[warmup_days:]
    steady_daily_mean = mean(steady_days)

    steady_start = warmup_days * day_s
    cohort_end = horizon_s - target_s
    cohort = [w for w in wagons if steady_start <= w.spec.release_s <= cohort_end]
    cohort_completed = [w for w in cohort if w.completed_s is not None]
    cohort_turns = sorted(float(w.completed_s - w.spec.release_s) for w in cohort_completed)
    cohort_le3h = sum(1 for d in cohort_turns if d <= target_s)

    bucket_s = 14_400
    samples_t: list[float] = []
    samples_wip: list[float] = []
    t = float(steady_start + bucket_s // 2)
    while t <= horizon_s - bucket_s // 2:
        active = sum(
            1
            for w in wagons
            if w.spec.release_s <= t and (w.completed_s is None or w.completed_s > t)
        )
        samples_t.append((t - steady_start) / float(day_s))
        samples_wip.append(float(active))
        t += bucket_s
    wip_drift_per_day = 0.0
    if len(samples_t) >= 2:
        tx = mean(samples_t)
        wy = mean(samples_wip)
        denom = sum((x - tx) ** 2 for x in samples_t)
        if denom > 0:
            wip_drift_per_day = sum((x - tx) * (y - wy) for x, y in zip(samples_t, samples_wip)) / denom

    p50 = cohort_turns[len(cohort_turns) // 2] if cohort_turns else None
    p95 = cohort_turns[min(len(cohort_turns) - 1, int(0.95 * (len(cohort_turns) - 1)))] if cohort_turns else None
    return {
        "total_days": total_days,
        "warmup_days": warmup_days,
        "horizon_s": horizon_s,
        "day_completions": day_completions,
        "day1_cold_start": day_completions[0],
        "steady_state_daily_mean": steady_daily_mean,
        "steady_state_cohort_size": len(cohort),
        "steady_state_cohort_completed": len(cohort_completed),
        "steady_state_cohort_le3h_count": cohort_le3h,
        "steady_state_cohort_le3h_rate": (cohort_le3h / len(cohort)) if cohort else None,
        "steady_state_mean_turnaround_s": mean(cohort_turns) if cohort_turns else None,
        "steady_state_p50_s": p50,
        "steady_state_p95_s": p95,
        "steady_state_max_s": max(cohort_turns) if cohort_turns else None,
        "steady_state_mean_wip": mean(samples_wip) if samples_wip else None,
        "wip_drift_per_day": wip_drift_per_day,
    }
