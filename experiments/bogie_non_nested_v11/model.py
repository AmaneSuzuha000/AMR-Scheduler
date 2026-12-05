"""Core problem model, discrete-event guarded simulator, and post-hoc verifier for non-nested bogie scheduling."""

from __future__ import annotations

from bisect import bisect_left, insort
from collections import defaultdict
from dataclasses import dataclass, field
from math import ceil, dist
import random
from types import MappingProxyType
from typing import Any

COMPONENTS: tuple[str, ...] = ("frame", "wheelset", "axlebox", "brake_rigging")
SAFETY_CRITICAL_COMPONENTS: frozenset[str] = frozenset({"frame", "wheelset"})
POOLED_COMPONENTS: frozenset[str] = frozenset({"axlebox", "brake_rigging"})
PAYLOAD_UNITS = MappingProxyType({"frame": 10, "wheelset": 5, "axlebox": 3, "brake_rigging": 1})
JUNCTIONS: tuple[str, ...] = ("J_WEST", "J_MID", "J_EAST")

COORDS_M: MappingProxyType[str, tuple[float, float]] = MappingProxyType(
    {
        "DEPOT": (90.0, 12.0),
        "DISASM": (20.0, 55.0),
        "ASM": (160.0, 55.0),
        "J_WEST": (45.0, 55.0),
        "J_MID": (90.0, 55.0),
        "J_EAST": (135.0, 55.0),
        "frame": (35.0, 95.0),
        "wheelset": (70.0, 95.0),
        "axlebox": (110.0, 95.0),
        "brake_rigging": (145.0, 95.0),
    }
)

# Junction traversal path per (component, phase in {'out', 'ret'})
LEG_JUNCTIONS: MappingProxyType[tuple[str, str], tuple[str, ...]] = MappingProxyType(
    {
        ("frame", "out"): ("J_WEST",),
        ("frame", "ret"): ("J_WEST", "J_MID"),
        ("wheelset", "out"): ("J_WEST", "J_MID"),
        ("wheelset", "ret"): ("J_MID", "J_EAST"),
        ("axlebox", "out"): ("J_WEST", "J_MID"),
        ("axlebox", "ret"): ("J_MID", "J_EAST"),
        ("brake_rigging", "out"): ("J_WEST", "J_MID", "J_EAST"),
        ("brake_rigging", "ret"): ("J_EAST",),
    }
)


@dataclass(frozen=True, slots=True)
class BogieVehicleClass:
    """One tooling-specialized vehicle class with explicit non-nested component compatibility."""

    name: str
    speed_mps: float
    footprint: int
    dock_s: int
    compatible: frozenset[str]
    is_bridge: bool = False

    def permits(self, component: str) -> bool:
        """Return whether tooling on this class fits ``component``."""
        return component in self.compatible


# Strictly non-nested capability sets: no linear inclusion chain holds across classes.
FRAME_AGV = BogieVehicleClass("Frame_AGV", 0.70, 3, 15, frozenset({"frame"}), is_bridge=False)
WHEELSET_AGV = BogieVehicleClass("Wheelset_AGV", 0.95, 2, 12, frozenset({"wheelset"}), is_bridge=False)
UNIVERSAL_HEAVY_AGV = BogieVehicleClass(
    "Universal_Heavy_AGV", 0.80, 3, 15, frozenset({"frame", "wheelset"}), is_bridge=True
)
FLEX_MEDIUM_AGV = BogieVehicleClass(
    "Flex_Medium_AGV", 1.05, 2, 10, frozenset({"wheelset", "axlebox"}), is_bridge=True
)
LIGHT_FLAT_AGV = BogieVehicleClass(
    "Light_Flat_AGV", 1.35, 1, 8, frozenset({"axlebox", "brake_rigging"}), is_bridge=False
)

NON_NESTED_CLASSES: tuple[BogieVehicleClass, ...] = (
    FRAME_AGV,
    WHEELSET_AGV,
    UNIVERSAL_HEAVY_AGV,
    FLEX_MEDIUM_AGV,
    LIGHT_FLAT_AGV,
)

# Matched nested control classes (monotone linear order: Heavy ⊃ Medium ⊃ Light)
NESTED_HEAVY_AGV = BogieVehicleClass("Nested_Heavy", 0.75, 3, 15, frozenset(COMPONENTS), is_bridge=True)
NESTED_MEDIUM_AGV = BogieVehicleClass(
    "Nested_Medium", 1.00, 2, 10, frozenset({"wheelset", "axlebox", "brake_rigging"}), is_bridge=True
)
NESTED_LIGHT_AGV = BogieVehicleClass("Nested_Light", 1.35, 1, 8, frozenset({"brake_rigging"}), is_bridge=False)


def is_capability_matrix_nested(classes: tuple[BogieVehicleClass, ...]) -> bool:
    """Return True iff compatible subsets of ``classes`` form a chain under set inclusion."""
    sets = [c.compatible for c in classes]
    for i, a in enumerate(sets):
        for j, b in enumerate(sets):
            if i < j and not (a <= b or b <= a):
                return False
    return True


@dataclass(frozen=True, slots=True)
class BogieAgent:
    """Individual AGV instance belonging to a capability class."""

    id: int
    vclass: BogieVehicleClass


@dataclass(frozen=True, slots=True)
class BogieJob:
    """One railway freight bogie undergoing disassembly -> 4 refurbishment branches -> reassembly."""

    id: int
    release_s: int
    due_s: int
    disasm_s: int
    asm_s: int
    refurb_s: MappingProxyType[str, int]


@dataclass(frozen=True, slots=True)
class LegSpec:
    """Deterministic physical timing breakdown of assigning ``agent`` to ``(bogie_id, component, phase)``."""

    agent_id: int
    total_s: int
    deliver_offset_s: int
    junction_windows: tuple[tuple[str, int, int], ...]  # (junction_id, offset_start_s, offset_end_s)


@dataclass(frozen=True, slots=True)
class BogieInstance:
    """Complete deterministic benchmark instance shared identically by CP-SAT and online schedulers."""

    name: str
    seed: int
    regime: str
    kitting_mode: str  # 'FULL_SERIAL_MATCHED' | 'HYBRID_KITTING'
    fleet_structure: str  # 'NON_NESTED' | 'NESTED'
    jobs: tuple[BogieJob, ...]
    agents: tuple[BogieAgent, ...]
    disasm_bays: int
    asm_bays: int
    refurb_bays: MappingProxyType[str, int]
    horizon_s: int
    leg_table: MappingProxyType[tuple[int, int, str, str], LegSpec] = field(repr=False)


def compute_leg_spec(agent: BogieAgent, component: str, phase: str) -> LegSpec:
    """Compute exact home-pickup-delivery-home and shared-junction reservation intervals."""
    origin = "DISASM" if phase == "out" else component
    dest = component if phase == "out" else "ASM"
    v = agent.vclass.speed_mps
    dock = agent.vclass.dock_s
    t_to_origin = max(4, ceil(dist(COORDS_M["DEPOT"], COORDS_M[origin]) / v))
    t_loaded = max(6, ceil(dist(COORDS_M[origin], COORDS_M[dest]) / v))
    t_return_home = max(4, ceil(dist(COORDS_M[dest], COORDS_M["DEPOT"]) / v))

    pick_done = t_to_origin + dock
    deliver_offset = pick_done + t_loaded + dock
    total_s = deliver_offset + t_return_home

    juncs = LEG_JUNCTIONS[(component, phase)]
    # Reserve each traversed junction strictly for physical intersection clearance (~10m span + footprint safety gap)
    per_j = max(6, ceil(10.0 / v) + 2 + agent.vclass.footprint)
    step_j = max(12, ceil(t_loaded / (len(juncs) + 1)))
    cursor = pick_done + 4
    windows: list[tuple[str, int, int]] = []
    for jid in juncs:
        windows.append((jid, cursor, cursor + per_j))
        cursor += step_j
    return LegSpec(
        agent_id=agent.id,
        total_s=total_s,
        deliver_offset_s=deliver_offset,
        junction_windows=tuple(windows),
    )


def _build_fleet(fleet_structure: str, regime: str) -> tuple[BogieAgent, ...]:
    if fleet_structure == "NESTED":
        # Matched count (10 AGVs for large / 6 for small)
        if regime == "Small":
            classes = (NESTED_HEAVY_AGV, NESTED_HEAVY_AGV, NESTED_MEDIUM_AGV, NESTED_MEDIUM_AGV, NESTED_LIGHT_AGV, NESTED_LIGHT_AGV)
        else:
            classes = (
                [NESTED_HEAVY_AGV] * 3
                + [NESTED_MEDIUM_AGV] * 4
                + [NESTED_LIGHT_AGV] * 3
            )
    else:
        if regime == "Small":
            # 6 non-nested AGVs covering all 4 components with overlapping bridges
            classes = [
                FRAME_AGV,
                UNIVERSAL_HEAVY_AGV,
                WHEELSET_AGV,
                FLEX_MEDIUM_AGV,
                LIGHT_FLAT_AGV,
                LIGHT_FLAT_AGV,
            ]
        elif regime == "Bridge_Scarce":
            # Tight 10-AGV non-nested fleet with only 1 Universal_Heavy and 1 Flex_Medium bridge
            classes = (
                [FRAME_AGV] * 2
                + [WHEELSET_AGV] * 2
                + [UNIVERSAL_HEAVY_AGV] * 1
                + [FLEX_MEDIUM_AGV] * 1
                + [LIGHT_FLAT_AGV] * 4
            )
        else:
            # Nominal & Asymmetric_Surge: 10 non-nested AGVs creating genuine bridge & tooling contention
            classes = (
                [FRAME_AGV] * 2
                + [WHEELSET_AGV] * 2
                + [UNIVERSAL_HEAVY_AGV] * 2
                + [FLEX_MEDIUM_AGV] * 2
                + [LIGHT_FLAT_AGV] * 2
            )
    return tuple(BogieAgent(i, vc) for i, vc in enumerate(classes))


def make_bogie_instance(
    seed: int,
    *,
    n_bogies: int = 24,
    regime: str = "Nominal",
    kitting_mode: str = "FULL_SERIAL_MATCHED",
    fleet_structure: str = "NON_NESTED",
    horizon_s: int | None = None,
) -> BogieInstance:
    """Create a reproducible bogie refurbishment scheduling instance."""
    rng = random.Random(seed)
    agents = _build_fleet(fleet_structure, regime)
    is_small = regime == "Small"
    disasm_bays = 1 if is_small else 2
    asm_bays = 1 if is_small else 2
    refurb_bays = MappingProxyType(
        {c: 1 for c in COMPONENTS}
        if is_small
        else {"frame": 3, "wheelset": 3, "axlebox": 2, "brake_rigging": 2}
    )

    jobs: list[BogieJob] = []
    cur_t = 0
    for i in range(n_bogies):
        if i > 0:
            gap = rng.randint(40, 120) if is_small else rng.randint(55, 130)
            cur_t += gap
        dis_d = rng.randint(35, 65) if is_small else rng.randint(90, 150)
        asm_d = rng.randint(40, 75) if is_small else rng.randint(100, 160)
        if regime == "Asymmetric_Surge" and (i % 2 == 0):
            # Surge in heavy frame + wheelset refurbishment load + axlebox spike
            ref = {
                "frame": rng.randint(280, 440),
                "wheelset": rng.randint(220, 380),
                "axlebox": rng.randint(210, 360),
                "brake_rigging": rng.randint(90, 160),
            }
        elif is_small:
            ref = {
                "frame": rng.randint(55, 110),
                "wheelset": rng.randint(45, 95),
                "axlebox": rng.randint(35, 75),
                "brake_rigging": rng.randint(25, 55),
            }
        else:
            ref = {
                "frame": rng.randint(180, 310),
                "wheelset": rng.randint(150, 270),
                "axlebox": rng.randint(130, 240),
                "brake_rigging": rng.randint(80, 150),
            }
        # High-takt due date anchored near critical path + realistic buffer (350-560s)
        est_cp = dis_d + max(ref.values()) + asm_d + (260 if is_small else 460)
        due_s = cur_t + est_cp + rng.randint(30, 180 if not is_small else 80)
        jobs.append(BogieJob(i, cur_t, due_s, dis_d, asm_d, MappingProxyType(ref)))

    table: dict[tuple[int, int, str, str], LegSpec] = {}
    for ag in agents:
        for j in jobs:
            for comp in COMPONENTS:
                if ag.vclass.permits(comp):
                    for ph in ("out", "ret"):
                        table[(ag.id, j.id, comp, ph)] = compute_leg_spec(ag, comp, ph)

    h = horizon_s if horizon_s is not None else (4000 if is_small else 24_000)
    return BogieInstance(
        name=f"bogie-{regime}-{fleet_structure}-{kitting_mode}-B{n_bogies}-s{seed}",
        seed=seed,
        regime=regime,
        kitting_mode=kitting_mode,
        fleet_structure=fleet_structure,
        jobs=tuple(jobs),
        agents=agents,
        disasm_bays=disasm_bays,
        asm_bays=asm_bays,
        refurb_bays=refurb_bays,
        horizon_s=h,
        leg_table=MappingProxyType(table),
    )


class JunctionCalendar:
    """Guarded tour reservation calendar tracking agent & shared junction exclusive leases."""

    def __init__(self) -> None:
        self.agv_busy: dict[int, list[tuple[int, int]]] = defaultdict(list)
        self.junc_busy: dict[str, list[tuple[int, int]]] = defaultdict(list)

    @staticmethod
    def _next_free(intervals: list[tuple[int, int]], start: int, end: int) -> int | None:
        i = bisect_left(intervals, (start,))
        if i > 0 and intervals[i - 1][1] > start:
            return intervals[i - 1][1]
        if i < len(intervals) and intervals[i][0] < end:
            return intervals[i][1]
        return None

    def earliest_feasible_depart(self, spec: LegSpec, ready_s: int) -> int:
        """Find minimum ``depart >= ready_s`` with zero AGV or junction conflict."""
        d = int(ready_s)
        while True:
            blk = self._next_free(self.agv_busy[spec.agent_id], d, d + spec.total_s)
            if blk is not None:
                d = max(d + 1, blk)
                continue
            conflict = False
            for jid, off0, off1 in spec.junction_windows:
                blk = self._next_free(self.junc_busy[jid], d + off0, d + off1)
                if blk is not None:
                    d = max(d + 1, blk - off0)
                    conflict = True
                    break
            if not conflict:
                return d

    def reserve(self, spec: LegSpec, depart_s: int) -> None:
        """Commit checked AGV and junction leases atomically."""
        if self._next_free(self.agv_busy[spec.agent_id], depart_s, depart_s + spec.total_s) is not None:
            raise RuntimeError(f"AGV {spec.agent_id} interval collision at {depart_s}")
        for jid, off0, off1 in spec.junction_windows:
            if self._next_free(self.junc_busy[jid], depart_s + off0, depart_s + off1) is not None:
                raise RuntimeError(f"Junction {jid} collision at {depart_s + off0}")
        insort(self.agv_busy[spec.agent_id], (depart_s, depart_s + spec.total_s))
        for jid, off0, off1 in spec.junction_windows:
            insort(self.junc_busy[jid], (depart_s + off0, depart_s + off1))


@dataclass(frozen=True, slots=True)
class ExecutedLeg:
    """Recorded transport leg execution used for KPIs and post-hoc schedule verification."""

    bogie_id: int
    component: str
    phase: str  # 'out' | 'ret'
    agent_id: int
    vclass: str
    ready_s: int
    depart_s: int
    deliver_s: int
    home_s: int
    junction_windows: tuple[tuple[str, int, int], ...]


@dataclass(frozen=True, slots=True)
class ScheduleResult:
    """Complete simulation or exact-solver schedule output + KPIs + audit verdict."""

    method: str
    instance_name: str
    kitting_mode: str
    fleet_structure: str
    disasm_intervals: dict[int, tuple[int, int, int]]  # bogie_id -> (bay_idx, start_s, end_s)
    refurb_intervals: dict[tuple[int, str], tuple[int, int, int]]  # (bogie_id, comp) -> (bay_idx, start_s, end_s)
    asm_intervals: dict[int, tuple[int, int, int]]  # bogie_id -> (bay_idx, start_s, end_s)
    executed_legs: tuple[ExecutedLeg, ...]
    pool_assignments: dict[tuple[int, str], int]  # (consumer_bogie, comp) -> supplier_bogie
    total_tardiness_s: int
    makespan_s: int
    on_time_rate: float
    completed_bogies: int
    objective_value: int
    wall_s: float
    integrity_errors: tuple[str, ...]
    solver_status: str = "SIMULATED"
    solver_gap: float | None = None


def verify_schedule_integrity(inst: BogieInstance, res: ScheduleResult) -> tuple[str, ...]:
    """Independently check 100% capability, precedence, kitting, bay, AGV, and junction invariants."""
    errors: list[str] = []
    agents_by_id = {a.id: a for a in inst.agents}
    jobs_by_id = {j.id: j for j in inst.jobs}
    legs_by_key: dict[tuple[int, str, str], ExecutedLeg] = {}

    agv_ivs: dict[int, list[tuple[int, int]]] = defaultdict(list)
    junc_ivs: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for leg in res.executed_legs:
        key = (leg.bogie_id, leg.component, leg.phase)
        if key in legs_by_key:
            errors.append(f"Duplicate leg execution {key}")
        legs_by_key[key] = leg
        ag = agents_by_id[leg.agent_id]
        if not ag.vclass.permits(leg.component):
            errors.append(f"Capability violation: {ag.vclass.name} assigned {leg.component}")
        if leg.depart_s < leg.ready_s or leg.deliver_s <= leg.depart_s or leg.home_s < leg.deliver_s:
            errors.append(f"Invalid leg timing {key}: {leg.ready_s}/{leg.depart_s}/{leg.deliver_s}/{leg.home_s}")
        agv_ivs[leg.agent_id].append((leg.depart_s, leg.home_s))
        for jid, s, e in leg.junction_windows:
            junc_ivs[jid].append((s, e))

    def _check_no_overlap(label: str, groups: dict[Any, list[tuple[int, int]]]) -> None:
        for gid, ivs in groups.items():
            ivs_sorted = sorted(ivs)
            for idx in range(1, len(ivs_sorted)):
                if ivs_sorted[idx][0] < ivs_sorted[idx - 1][1]:
                    errors.append(f"Overlap on {label} {gid}: {ivs_sorted[idx - 1]} vs {ivs_sorted[idx]}")

    _check_no_overlap("AGV", agv_ivs)
    _check_no_overlap("Junction", junc_ivs)

    dis_bays: dict[int, list[tuple[int, int]]] = defaultdict(list)
    asm_bays: dict[int, list[tuple[int, int]]] = defaultdict(list)
    ref_bays: dict[tuple[str, int], list[tuple[int, int]]] = defaultdict(list)

    used_pool: dict[str, set[int]] = {c: set() for c in POOLED_COMPONENTS}
    for j in inst.jobs:
        if j.id not in res.disasm_intervals or j.id not in res.asm_intervals:
            errors.append(f"Incomplete bogie {j.id}")
            continue
        db, ds, de = res.disasm_intervals[j.id]
        if ds < j.release_s or de - ds < j.disasm_s:
            errors.append(f"Disasm timing error bogie {j.id}")
        dis_bays[db].append((ds, de))

        ab, as_, ae = res.asm_intervals[j.id]
        if ae - as_ < j.asm_s:
            errors.append(f"Asm duration error bogie {j.id}")
        asm_bays[ab].append((as_, ae))

        for comp in COMPONENTS:
            out_leg = legs_by_key.get((j.id, comp, "out"))
            ret_leg = legs_by_key.get((j.id, comp, "ret"))
            ref_iv = res.refurb_intervals.get((j.id, comp))
            if out_leg is None or ret_leg is None or ref_iv is None:
                errors.append(f"Missing subline chain {(j.id, comp)}")
                continue
            rb, rs, re = ref_iv
            ref_bays[(comp, rb)].append((rs, re))
            if out_leg.depart_s < de:
                errors.append(f"Out leg before disasm end {(j.id, comp)}")
            if rs < out_leg.deliver_s:
                errors.append(f"Refurb before out delivery {(j.id, comp)}")
            if re - rs < j.refurb_s[comp]:
                errors.append(f"Refurb duration short {(j.id, comp)}")
            if ret_leg.depart_s < re:
                errors.append(f"Ret leg before refurb end {(j.id, comp)}")

            if inst.kitting_mode == "FULL_SERIAL_MATCHED" or comp in SAFETY_CRITICAL_COMPONENTS:
                if as_ < ret_leg.deliver_s:
                    errors.append(f"Kitting precedence violation {(j.id, comp)}: asm {as_} < ret {ret_leg.deliver_s}")
            else:
                sup_id = res.pool_assignments.get((j.id, comp), j.id)
                if sup_id in used_pool[comp]:
                    errors.append(f"Double-consumed pool unit {(sup_id, comp)}")
                used_pool[comp].add(sup_id)
                sup_ret = legs_by_key.get((sup_id, comp, "ret"))
                if sup_ret is None or as_ < sup_ret.deliver_s:
                    errors.append(f"Pooled kitting violation {(j.id, comp)} from {sup_id}")

    _check_no_overlap("DisasmBay", dis_bays)
    _check_no_overlap("AsmBay", asm_bays)
    _check_no_overlap("RefurbBay", ref_bays)
    return tuple(errors)
