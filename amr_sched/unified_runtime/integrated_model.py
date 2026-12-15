"""Shared repair-class, machine-work and priority conventions for Plan v14."""

from dataclasses import dataclass
from enum import Enum
from math import isfinite
from random import Random

from amr_sched.algorithms.bmf_fj import NON_NESTED_CLASSES
from amr_sched.rf_mars.hetero_fleet import CLASSES, PAYLOAD_UNITS
from amr_sched.rf_mars.schema import BRANCHES


class RepairClass(str, Enum):
    LIGHT = 'LIGHT'
    STANDARD = 'STANDARD'
    HEAVY = 'HEAVY'


@dataclass(frozen=True)
class RepairProfile:
    # Field order is disassembly, bogie, wheelset, coupler, brake valve, assembly.
    multipliers: tuple[float, ...]
    bogie_rework: float
    wheelset_rework: float
    due_window_s: int
    tardiness_weight: int
    coupler_rework: float = 0.0
    brake_valve_rework: float = 0.0


PROFILES = {
    RepairClass.LIGHT: RepairProfile((.80, .72, .76, .83, .86, .81), .03, .04, 5700, 1),
    RepairClass.STANDARD: RepairProfile((1., 1., 1., 1., 1., 1.), .125, .125, 8100, 2),
    RepairClass.HEAVY: RepairProfile((1.28, 1.50, 1.47, 1.23, 1.28, 1.32), .52, .63, 9900, 4),
}
MIXES = {'standard': (0., 1., 0.), 'balanced': (.30, .45, .25), 'heavy_peak': (.20, .25, .55)}
MODES = frozenset({'fifo', 'edd', 'spt', 'cr', 'bottleneck_slack', 'coupled_lookahead', 'dual_critical_path'})
WORK_STAGES = ('disassembly', *BRANCHES, 'assembly')
BOGIE_BLOCKS = ('bogie_disassemble', 'bogie_core', 'bogie_reassemble')
BAY_STAGES = frozenset((*WORK_STAGES, *BOGIE_BLOCKS))
BOGIE_FRACTIONS = (.30, .30, .40)
# Additional teardown/refit checks and nested wheelset verification (machine seconds).
NESTED_WORK_S = {'bogie': 360, 'wheelset': 240}
VEHICLE_TYPES = {v.name: v for v in (*CLASSES, *NON_NESTED_CLASSES)}


@dataclass(frozen=True)
class IntegratedScheduleConfig:
    work_budget_matched: bool = False
    repair_class_mix: dict[str, float] | str | None = None
    bay_capacities_override: dict[str, int] | None = None
    fleet_mix_override: dict[str, int] | None = None
    station_priority_mode: str = 'fifo'
    enable_all_subline_rework: bool = False
    rework_probability_override: dict[str, float] | None = None

    def __post_init__(self):
        if type(self.enable_all_subline_rework) is not bool:
            raise ValueError('enable_all_subline_rework must be bool')
        overrides = self.rework_probability_override
        if overrides is not None:
            if (not isinstance(overrides, dict) or overrides.keys() - set(BRANCHES)
                    or any(type(v) not in (int, float) or not isfinite(v) or not 0 <= v <= 1
                           for v in overrides.values())):
                raise ValueError('Invalid rework_probability_override')
            object.__setattr__(self, 'rework_probability_override', dict(overrides))
        if type(self.work_budget_matched) is not bool:
            raise ValueError('work_budget_matched must be bool')
        if self.station_priority_mode not in MODES:
            raise ValueError(f'station_priority_mode must be one of {sorted(MODES)}')
        mix = self.repair_class_mix
        if isinstance(mix, str):
            if mix not in MIXES:
                raise ValueError(f'Unknown repair class mix {mix!r}')
        elif mix is not None:
            if (not isinstance(mix, dict) or mix.keys() - {c.value for c in RepairClass}
                    or any(type(v) not in (int, float) or not isfinite(v) or v < 0 for v in mix.values())
                    or not 0 < sum(mix.values()) < float('inf')):
                raise ValueError('repair_class_mix requires finite nonnegative weights for known classes')
            object.__setattr__(self, 'repair_class_mix', dict(mix))
        self._validate_counts('bay_capacities_override', BAY_STAGES, 1)
        self._validate_counts('fleet_mix_override', VEHICLE_TYPES.keys(), 0)
        if self.fleet_mix_override is not None:
            fleet = self.fleet(sum(self.fleet_mix_override.values()))
            if any(not any(v.permits(c, PAYLOAD_UNITS[c]) for v in fleet) for c in BRANCHES):
                raise ValueError('fleet_mix_override must cover all four branches')

    def _validate_counts(self, name, keys, minimum):
        counts = getattr(self, name)
        if counts is not None:
            if (not isinstance(counts, dict) or counts.keys() - keys
                    or any(type(n) is not int or n < minimum for n in counts.values())):
                raise ValueError(f'Invalid {name}: expected known names and integer counts >= {minimum}')
            object.__setattr__(self, name, dict(counts))

    @property
    def class_enabled(self):
        return (self.repair_class_mix is not None or self.work_budget_matched
                or self.enable_all_subline_rework or self.rework_probability_override is not None)

    @property
    def probabilities(self):
        mix = self.repair_class_mix
        if isinstance(mix, dict):
            total = sum(mix.values())
            return tuple(mix.get(c.value, 0.) / total for c in RepairClass)
        return MIXES[mix or 'standard']

    def repair_class(self, seed, wagon_id):
        return Random(f'v260/class/{seed}/{wagon_id}').choices(tuple(RepairClass), self.probabilities)[0]

    def fleet(self, size):
        if self.fleet_mix_override is None:
            return None
        if sum(self.fleet_mix_override.values()) != size:
            raise ValueError('fleet_mix_override counts must sum to config.fleet_size')
        return tuple(v for name, v in VEHICLE_TYPES.items() for _ in range(self.fleet_mix_override.get(name, 0)))


def stage_multiplier(repair_class, stage):
    stage = 'bogie' if stage in BOGIE_BLOCKS else stage
    return PROFILES[repair_class].multipliers[WORK_STAGES.index(stage)]


def rework_probability(repair_class, component, config=None):
    """Return the public class prior, including explicit per-component overrides."""
    if config is not None and component in (config.rework_probability_override or {}):
        return config.rework_probability_override[component]
    if component not in NESTED_WORK_S:
        if config is None or not config.enable_all_subline_rework or component not in BRANCHES:
            return 0.
        # Opt-in branch priors stay below the bogie/wheelset inspection rates.
        authored = getattr(PROFILES[repair_class], f'{component}_rework')
        return authored or {RepairClass.LIGHT: .02, RepairClass.STANDARD: .08, RepairClass.HEAVY: .30}[repair_class]
    return getattr(PROFILES[repair_class], f'{component}_rework')


def rework(repair_class, seed, wagon_id, component, *, config=None,
           enable_all_subline_rework=False, rework_probability_override=None):
    if config is None and (enable_all_subline_rework or rework_probability_override is not None):
        config = IntegratedScheduleConfig(enable_all_subline_rework=enable_all_subline_rework,
                                          rework_probability_override=rework_probability_override)
    probability = rework_probability(repair_class, component, config)
    return Random(f'v260/rework/{component}/{seed}/{wagon_id}').random() < probability


def rework_seconds(component, short=False, coupled_wheelset=False, *, config=None,
                   enable_all_subline_rework=False, rework_probability_override=None):
    if component == 'bogie':
        return 60 if short else 300
    if component == 'wheelset':
        if coupled_wheelset:
            return 30 if short else 300
        return 90 if short else 420
    enabled = enable_all_subline_rework or component in (rework_probability_override or {})
    if config is not None:
        enabled = config.enable_all_subline_rework or component in (config.rework_probability_override or {})
    if enabled and component in {'coupler', 'brake_valve'}:
        return (45 if short else 180) if component == 'coupler' else (30 if short else 120)
    return 0


def expected_machine_work(wagons, config, *, nested, short=False, coupled_wheelset_s=None,
                          fixed_branch_work=None):
    """Expected busy seconds over independent class/rework draws for the authored workload.

    Coupled wheelset work is the sum of its device recipe, not elapsed dwell, transfers or
    queue time. Fixed branch work can include the pre-existing non-class-dependent holds.
    The flat reference uses identical inputs/class probabilities, differing only in nesting.
    """
    fixed_branch_work = fixed_branch_work or {}
    total = 0.
    for wagon in wagons:
        base = dict(zip(WORK_STAGES, (wagon.disassembly_s, *wagon.service_s, wagon.assembly_s)))
        if coupled_wheelset_s is not None:
            base['wheelset'] = coupled_wheelset_s
        for repair_class, probability in zip(RepairClass, config.probabilities):
            total += probability * sum(
                (seconds + (NESTED_WORK_S.get(stage, 0) if nested else 0)) * stage_multiplier(repair_class, stage)
                + fixed_branch_work.get((wagon.id, stage), 0)
                + rework_probability(repair_class, stage, config) * rework_seconds(
                    stage, short, coupled_wheelset_s is not None, config=config)
                for stage, seconds in base.items()
            )
    return total
