"""Paired live-simulation regimes for the bottleneck and policy study."""
from dataclasses import dataclass, replace

from amr_sched.algorithms.deta import RouteRequest
from amr_sched.algorithms.hj_coopt import HJCoOptConfig
from amr_sched.rf_mars.kitting_dag import Workload, make_workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.algorithm_registry import AlgorithmRegistry
from amr_sched.unified_runtime.session import UnifiedSession
from amr_sched.unified_runtime.shift_takt import ShiftCalendar


@dataclass(frozen=True)
class Regime:
    id: str
    label: str
    wagons: int
    agvs: int
    shift_hours: int
    preset: str
    class_mix: str
    release_span_hours: float
    wave_size: int
    bays: dict[str, int] | None = None
    fleet: dict[str, int] | None = None
    due_multiplier: float = 1.0


REGIMES = (
    Regime('R1', 'Nominal Joint Feasibility', 50, 100, 24, 'M2-Std', 'standard', 20, 1),
    Regime('R2', 'High-Throughput Main-Line Bottleneck', 100, 100, 16, 'M2-Std', 'standard', 12, 5,
           bays={'disassembly': 1, 'assembly': 1}),
    Regime('R3', 'Fleet-Constrained Intralogistics Bottleneck', 65, 40, 16, 'M2-Std', 'standard', 12, 2,
           fleet={'Frame_AGV': 4, 'Wheelset_AGV': 4, 'Flex_Medium_AGV': 4, 'Light_Flat_AGV': 28}),
    Regime('R4', 'Nested Bogie-Wheelset Coupling Stress', 75, 100, 16, 'M2-Ext', 'heavy_peak', 12, 2,
           bays={'bogie_core': 1, 'wheelset': 1}),
    Regime('R5', 'Multi-Class Mixed Tight-Window Peak', 90, 85, 16, 'M2-Ext-Matched', 'balanced', 12, 3),
)

POLICIES = ('FIFO_Nearest', 'SPT_Nearest', 'BMF-FJ_CoupledLookahead')
PRIORITIES = dict(zip(POLICIES, ('fifo', 'spt', 'coupled_lookahead')))


class GreedyFifoAdmission:
    """Naive job ordering with the same guarded route admission/physical plant."""
    def propose(self, now_s, jobs, carriers, costs, *, blocked_jobs=(), **kwargs):
        free = {a.id for a in carriers}
        blocked = set(blocked_jobs)
        pairs = []
        for job in sorted(jobs, key=lambda j: (j.released_s, j.id)):
            options = [(costs[a, job.id], a) for a in free if (a, job.id) in costs]
            if job.id not in blocked and options:
                _, carrier = min(options)
                pairs.append(RouteRequest(job.id, carrier))
                free.remove(carrier)
        return pairs


class PrimaryRoute:
    """No rolling route improvement; the normal reservation shield still applies."""
    def propose(self, primary, alternate=None, **kwargs):
        return primary


class GreedyRegistry(AlgorithmRegistry):
    def resolve_session(self, **kwargs):
        providers = super().resolve_session(**kwargs)
        providers = list(providers)
        for i, policy in ((2, GreedyFifoAdmission()), (3, PrimaryRoute())):
            row = providers[i]
            providers[i] = replace(row, implementation=policy, provenance=replace(
                row.provenance, provider_id=type(policy).__name__, theorem_applicable=False))
        return tuple(providers)


def build_workload(seed, regime):
    """Release equal seeded repair work in shift-relative waves, with small release jitter."""
    count, wave = regime.wagons, regime.wave_size
    period = int(regime.release_span_hours * 3600 / max(1, (count + wave - 1) // wave))
    workload = make_workload(seed, waves=(count + wave - 1) // wave, wagons_per_wave=wave,
                             wave_period_s=period, release_jitter_s=30)
    return Workload(workload.wagons[:count])


CALIBRATED_REGIMES = ('R1', 'R2_Cal', 'R3_Cal', 'R4_Cal', 'R5_Cal')
EXTREME_REGIMES = tuple(replace(r, id=f'{r.id}_Extreme') for r in REGIMES[1:])
CONFIRMATION_POLICIES = ('FIFO_Nearest', 'SPT_Nearest', 'BMF_FJ_Coupled', 'HJ_CoOpt_Full')
ABLATION_SWITCHES = {
    'Abl_NoRelease': ('enable_release_pacing',),
    'Abl_NoAdmission': ('enable_adaptive_admission',),
    'Abl_NoStationPrio': ('enable_coupled_station_priority',),
    'Abl_NoChainDispatch': ('enable_chain_agv_dispatch',),
    'Abl_NoReleaseAdmission': ('enable_release_pacing', 'enable_adaptive_admission'),
    'Abl_NoStationDispatch': ('enable_coupled_station_priority', 'enable_chain_agv_dispatch'),
}


def make_session(seed, regime, policy, *, workload=None, corridor_capacity_factor=1, **overrides):
    if policy not in (*POLICIES, *CONFIRMATION_POLICIES, *ABLATION_SWITCHES):
        raise ValueError(policy)
    horizon = regime.shift_hours * 3600
    hj = policy == 'HJ_CoOpt_Full' or policy in ABLATION_SWITCHES
    policy = POLICIES[-1] if policy == 'BMF_FJ_Coupled' else policy
    return UnifiedSession.from_preset(
        f'{regime.id}-{policy}-{seed}', 'railway03_slp', preset=regime.preset,
        workload=workload if workload is not None else build_workload(seed, regime), config=RunConfig(seed=seed, fleet_size=regime.agvs, horizon_s=horizon),
        tick_s=horizon, frame_retention=1, shift_calendar=ShiftCalendar.preset(regime.shift_hours),
        algorithm_registry=None if policy == POLICIES[-1] else GreedyRegistry(),
        dispatch_chaining=policy == POLICIES[-1],
        repair_class_mix=regime.class_mix, bay_capacities_override=regime.bays, fleet_mix_override=regime.fleet,
        station_priority_mode=PRIORITIES['SPT_Nearest' if hj else policy],
        hj_coopt=HJCoOptConfig(**dict.fromkeys(ABLATION_SWITCHES.get(policy, ()), False)) if hj else None,
        due_allowance_multiplier=regime.due_multiplier, corridor_capacity_factor=corridor_capacity_factor,
        **overrides,
    )

# Five-seed SPT calibration. R1 retains its offered workload and equipment.
CALIBRATED_REGIME_SPECS = (replace(REGIMES[0], due_multiplier=.91),
    *(replace(regime, id=name, wagons=count, due_multiplier=k)
      for regime, name, count, k in zip(REGIMES[1:], CALIBRATED_REGIMES[1:],
                                        (40, 38, 45, 36), (2.20, 2.42, 2.48, 2.30))))
