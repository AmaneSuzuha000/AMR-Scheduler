"""Closed-loop serialized nine-part execution on the real RF-MARS engine.

Expected demand is inducted before dispatch and is never inferred from released jobs.
Transport is executed by :class:`RFMarsEngine`; this module owns only the serialized
process queues and translates observed pickup/delivery milestones into Wave 1 custody
transitions.  No transport duration or collision result is synthesized here.
"""

from __future__ import annotations

import json
from collections import defaultdict, deque
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import asdict, dataclass, field, replace
from math import ceil, floor, isfinite
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from .physical_projection import PhysicalShopProjection

from amr_sched.algorithms.uok_rh import UokRhConfig, validate_calibrated_validation_config
from amr_sched.rf_mars.kitting_dag import TURNAROUND_TARGET_S, WagonSpec, Workload
from amr_sched.rf_mars.simulator import RunConfig, Transport

from .delivery_kpis import enable_delivery_kpis, finalize_delivery_kpis
from .integrated_model import BOGIE_FRACTIONS, IntegratedScheduleConfig
from .mes_wms_adapter import MesWmsStore
from .physical_bom import (
    EVIDENCE_TIER_9PART,
    BatchingContract,
    ExpectedDemandLedger,
    ExpectedLegSpec,
    PartInstance,
)
from .physical_receipts import reconcile_physical_receipts
from .production_frontier import SCHEMA_VERSION as PRODUCTION_FRONTIER_SCHEMA
from .production_frontier import (
    ProductionOrderApplication,
    ProductionOrderError,
    ProductionOrderProposal,
    ProductionStartError,
    build_proposal,
    completion_sum_score,
    inspect_frontier,
    policy_orders,
    validate_proposal,
)
from .r3_runtime import R3Config
from .rf_mars_engine import RFMarsEngine
from .scenario_loader import ScenarioSpec, load_scenario
from .shift_takt import ShiftCalendar
from .subline_tracker import SublineTracker

# F1_parametric_9part + T1_industry_timing.  These are nominal engineering
# assumptions, not site-calibrated T2 observations.  The wheelset duration is the
# sum of identify/open, NDT preparation/inspection, lathe, grease, press and finish
# operations in the authored G4 recipe; transport dock time remains engine-owned.
T1_PER_PART_NOMINAL_S: Mapping[str, float] = MappingProxyType({
    "disassembly": 600.0,
    "bogie_disassemble": 300.0,
    "bogie_core": 600.0,
    "bogie_reassemble": 300.0,
    "wheelset": 1140.0,
    "coupler": 600.0,
    "brake_valve": 600.0,
    "assembly": 600.0,
})
_CAPACITY_STAGES = (
    "disassembly",
    "bogie_disassemble",
    "bogie_core",
    "bogie_reassemble",
    "wheelset",
    "coupler",
    "brake_valve",
    "assembly",
)
_BOM_STAGES = frozenset((*_CAPACITY_STAGES, "bogie"))


@dataclass(frozen=True)
class Physical9PartConfig:
    """Opt-in controls for the serialized physical bridge."""

    batching_contract: Literal["single_part", "legal_carrier_batched"] = "single_part"
    process_topology_mode: Literal["nested_blocks", "flat_4branch"] = "nested_blocks"
    timing_profile: Literal["T1_industry_timing", "F1_default"] = "T1_industry_timing"
    physical_policy: Literal["off", "strong_decoupled", "h7_m0_bnb", "uok_rh"] = "off"
    shift_hours: int = 24
    enable_wms_strict: bool = True
    enable_r3_charging: bool = False
    r3_config: R3Config | None = None
    uok_rh_config: UokRhConfig | None = None
    bay_capacities: Mapping[str, int] | None = None
    fleet_size: int = 20
    fleet_mix_override: Mapping[str, int] | None = None
    horizon_s: float = 86400.0
    seed: int = 20261217
    decision_latency_mode: Literal["zero", "fixed_s", "measured_wall"] = "zero"
    decision_latency_s: float = 0.0
    production_order_mode: Literal["legacy", "coalesced_fifo", "shortest_eligible"] = "legacy"
    enable_combined_execution: bool = False

    def __post_init__(self) -> None:
        if type(self.enable_combined_execution) is not bool:
            raise ValueError("enable_combined_execution must be bool")
        if self.enable_combined_execution and (
            self.physical_policy == "off" or self.production_order_mode == "legacy"
        ):
            raise ValueError(
                "Combined execution requires a physical transport policy and non-legacy production ordering"
            )
        if self.production_order_mode not in {"legacy", "coalesced_fifo", "shortest_eligible"}:
            raise ValueError("Unknown production_order_mode")
        if self.production_order_mode != "legacy":
            if self.physical_policy != "off" and not self.enable_combined_execution:
                raise ValueError("Production ordering cannot be combined with physical transport policies")
            if self.decision_latency_mode != "zero" or self.decision_latency_s != 0:
                raise ValueError("Production ordering supports only zero decision latency")
            if self.batching_contract != "single_part" or self.process_topology_mode != "nested_blocks":
                raise ValueError("Production ordering supports only single_part nested_blocks")
        if self.batching_contract not in {"single_part", "legal_carrier_batched"}:
            raise ValueError("Unknown batching_contract")
        if self.physical_policy not in {"off", "strong_decoupled", "h7_m0_bnb", "uok_rh"}:
            raise ValueError(f"Unsupported physical_policy {self.physical_policy!r}")
        if self.decision_latency_mode not in {"zero", "fixed_s", "measured_wall"}:
            raise ValueError("Unknown decision_latency_mode")
        if (
            isinstance(self.decision_latency_s, bool)
            or not isinstance(self.decision_latency_s, (int, float))
            or not isfinite(float(self.decision_latency_s))
            or self.decision_latency_s < 0
        ):
            raise ValueError("decision_latency_s must be finite and nonnegative")
        if self.physical_policy == "off" and self.decision_latency_mode != "zero":
            raise ValueError("Physical decision latency requires an explicit physical_policy")
        if self.process_topology_mode not in {"nested_blocks", "flat_4branch"}:
            raise ValueError("Unknown process_topology_mode")
        if self.timing_profile not in {"T1_industry_timing", "F1_default"}:
            raise ValueError("Unknown timing_profile")
        if self.physical_policy != "off" and (
            self.batching_contract != "single_part" or self.process_topology_mode != "nested_blocks"
        ):
            raise ValueError("Physical C1 policies support only single_part nested_blocks")
        ShiftCalendar.preset(self.shift_hours)
        if type(self.enable_wms_strict) is not bool or type(self.enable_r3_charging) is not bool:
            raise ValueError("WMS and R3 switches must be bool")
        if self.r3_config is not None and not isinstance(self.r3_config, R3Config):
            raise ValueError("r3_config must be an R3Config or None")
        if self.uok_rh_config is not None:
            if not isinstance(self.uok_rh_config, UokRhConfig):
                raise ValueError("uok_rh_config must be a UokRhConfig or None")
            if self.physical_policy != "uok_rh":
                raise ValueError("uok_rh_config requires physical_policy='uok_rh'")
            validate_calibrated_validation_config(self.uok_rh_config)
        if type(self.fleet_size) is not int or self.fleet_size < 1:
            raise ValueError("fleet_size must be a positive integer")
        if type(self.seed) is not int:
            raise ValueError("seed must be an integer")
        if isinstance(self.horizon_s, bool) or not isinstance(self.horizon_s, (int, float)):
            raise ValueError("horizon_s must be finite and positive")
        if not isfinite(float(self.horizon_s)) or self.horizon_s <= 0:
            raise ValueError("horizon_s must be finite and positive")
        if self.bay_capacities is not None:
            if not isinstance(self.bay_capacities, Mapping) or set(self.bay_capacities) - _BOM_STAGES:
                raise ValueError("bay_capacities contains an unknown stage")
            if any(type(value) is not int or value < 1 for value in self.bay_capacities.values()):
                raise ValueError("Every bay capacity must be a positive integer")
            object.__setattr__(self, "bay_capacities", MappingProxyType(dict(self.bay_capacities)))
        if self.fleet_mix_override is not None:
            if not isinstance(self.fleet_mix_override, Mapping):
                raise ValueError("fleet_mix_override must be a mapping")
            if any(type(value) is not int or value < 0 for value in self.fleet_mix_override.values()):
                raise ValueError("Fleet class counts must be nonnegative integers")
            if sum(self.fleet_mix_override.values()) != self.fleet_size:
                raise ValueError("fleet_mix_override counts must sum to fleet_size")
            object.__setattr__(self, "fleet_mix_override", MappingProxyType(dict(self.fleet_mix_override)))


@dataclass(frozen=True)
class Physical9PartReport:
    """Detached, JSON-safe result of one closed-loop run."""

    scenario_id: str
    bom_granularity: str
    evidence_tier: str
    timing_tier: str
    batching_contract: str
    process_topology_mode: str
    legs_per_wagon: int
    wagons_inducted: int
    wagons_completed: int
    wagons_within_3h: int
    within_3h_rate: float | None
    mean_turnaround_s: float | None
    max_turnaround_s: float | None
    expected_legs_count: int
    released_legs_count: int
    verified_agv_legs_count: int
    agv_required_coverage_pct: float
    ownership_violations: tuple[str, ...]
    genealogy_violations: tuple[str, ...]
    unmatched_parts: tuple[str, ...]
    collisions: int
    exclusive_violations: int
    deadlocks: int
    wms_expected_consumables: dict[str, int]
    wms_deducted_consumables: dict[str, int]
    wms_stockout_holds: int
    battery_summary: dict[str, Any] | None
    subline_reconciliation: dict[str, Any]
    stage_utilization: dict[str, float]
    wagon_records: tuple[dict[str, Any], ...]
    wagons_eligible: int
    wagons_incomplete: int
    observed_end_s: float
    observation_open_seconds: float
    stage_busy_open_seconds: dict[str, float]
    stage_open_bay_seconds: dict[str, float]
    completed_operation_counts: dict[str, int]
    physical_receipts: dict[str, Any]
    delivery_kpis: dict[str, Any] | None = None
    physical_policy_trace: dict[str, Any] | None = None
    battery_acceptance: dict[str, Any] = field(default_factory=lambda: {
        "enabled": False,
        "accepted": False,
        "trace_complete": False,
        "raw_reserve_breach_count": None,
        "reason": "battery acceptance was not evaluated",
    })
    production_order_trace: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return lists/primitives only, suitable for canonical JSON serialization."""
        payload = asdict(self)
        if self.production_order_trace is None:
            payload.pop("production_order_trace")
        return json.loads(json.dumps(payload, sort_keys=True, allow_nan=False))


@dataclass
class _BomTransport(Transport):
    """A real engine transport whose payload describes a legal multi-part batch."""

    leg_key: str = ""
    payload_units: int = 1

    @property
    def payload(self) -> int:
        return self.payload_units


@dataclass
class _Operation:
    token: str
    wagon_id: int
    stage: str
    part_ids: tuple[str, ...]
    facility: str
    duration_s: float
    started_s: float | None = None
    finished_s: float | None = None
    bay_slot: int | None = None


@dataclass
class _WagonRuntime:
    spec: WagonSpec
    parts: tuple[PartInstance, ...]
    legs: tuple[ExpectedLegSpec, ...]
    facilities: dict[str, str]
    serviced: set[str] = field(default_factory=set)
    queued: set[str] = field(default_factory=set)
    record: dict[str, Any] = field(default_factory=dict)


def _battery_acceptance(battery: Mapping[str, Any] | None) -> dict[str, Any]:
    """Fail closed unless the opt-in raw-energy trace is complete and clean."""
    audit = battery.get("h4_energy_audit") if isinstance(battery, Mapping) else None
    if not isinstance(audit, Mapping):
        reason = "R3 battery projection or H4 energy audit is absent"
        return {
            "enabled": False,
            "accepted": False,
            "trace_complete": False,
            "raw_reserve_breach_count": None,
            "raw_reserve_breach_count_unavailable_reason": reason,
            "trace_sha256": None,
            "reason": reason,
        }
    enabled = audit.get("enabled") is True
    trace_complete = audit.get("trace_complete") is True
    breach_count = audit.get("raw_reserve_breach_count")
    count_valid = type(breach_count) is int and breach_count >= 0
    accepted = bool(
        enabled and trace_complete and count_valid and breach_count == 0
        and audit.get("accepted") is True
    )
    reason = None if accepted else (
        audit.get("acceptance_rejected_reason")
        or audit.get("trace_unavailable_reason")
        or "H4 battery acceptance evidence is disabled, absent, or invalid"
    )
    return {
        "enabled": enabled,
        "accepted": accepted,
        "trace_complete": trace_complete,
        "raw_reserve_breach_count": breach_count if count_valid else None,
        "raw_reserve_breach_count_unavailable_reason": (
            None if count_valid else "raw reserve count unavailable from incomplete audit"
        ),
        "reserve_crossing_count": audit.get("reserve_crossing_count"),
        "trace_sha256": audit.get("trace_sha256"),
        "reason": reason,
    }


class _Physical9PartDriver:
    def __init__(self, scenario: ScenarioSpec, workload: Workload, config: Physical9PartConfig) -> None:
        self.scenario = scenario
        self.workload = workload
        self.config = config
        self.contract = (
            BatchingContract.single_part(config.process_topology_mode)
            if config.batching_contract == "single_part"
            else BatchingContract.legal_carrier_batched(config.process_topology_mode)
        )
        self.calendar = ShiftCalendar.preset(config.shift_hours)
        self.ledger = ExpectedDemandLedger()
        self.tracker = SublineTracker(scenario)
        self.wms = MesWmsStore(scenario)
        self.wagons: dict[int, _WagonRuntime] = {}
        self.eligible_wagon_ids = tuple(
            wagon.id
            for wagon in sorted(workload.wagons, key=lambda row: (row.release_s, row.id))
            if 0 <= wagon.release_s < config.horizon_s
        )
        self.operations: dict[str, _Operation] = {}
        self.queues: dict[str, deque[str]] = defaultdict(deque)
        self.active: dict[str, dict[str, float]] = defaultdict(dict)
        self.busy_intervals: dict[str, list[tuple[str, float, float]]] = defaultdict(list)
        self.job_legs: dict[int, ExpectedLegSpec] = {}
        self.released_keys: set[str] = set()
        self.material_commits: set[str] = set()
        self.stockout_hold_keys: set[str] = set()
        self.replenishment_events: set[str] = set()
        self.log_cursor = 0
        self.observed_pickups: set[int] = set()
        self.observed_deliveries: set[int] = set()
        self.completed = 0
        self.production_revision = 0
        self._pump_requested = False
        self._closure_event_s: float | None = None
        self._proposal_counter = 0
        self._outstanding_generation: int | None = None
        self._applying_generation: int | None = None
        self._production_trace: dict[str, Any] = {
            "schema_version": PRODUCTION_FRONTIER_SCHEMA,
            "mode": config.production_order_mode,
            "score_scope": "fixed-facility queued-stage completion sum; not turnaround prediction",
            "decisions": [],
            "operations": {},
            "rejections": [],
        }
        self._physical_policy_bridge = None
        integrated = IntegratedScheduleConfig(
            bay_capacities_override=dict(config.bay_capacities or {}) or None,
            fleet_mix_override=dict(config.fleet_mix_override or {}) or None,
        )
        run_config = RunConfig(
            fleet_size=config.fleet_size,
            horizon_s=max(1, int(ceil(config.horizon_s))),
            seed=config.seed,
            starvation_s=max(1, min(1800, int(ceil(config.horizon_s)))),
        )
        rolling_policy = None
        if config.physical_policy == "strong_decoupled":
            from amr_sched.algorithms.bmf_fj import BMFFJDispatcher
            rolling_policy = BMFFJDispatcher()
        self.engine = RFMarsEngine(
            scenario,
            Workload(()),
            run_config,
            shift_calendar=self.calendar,
            process_topology_mode=config.process_topology_mode,
            wms_inventory_mode="strict_causal" if config.enable_wms_strict else "legacy_accounting",
            integrated_config=integrated,
            rolling_policy=rolling_policy,
            # Policy choice must not change the exogenous physical fleet being compared.
            rolling_policy_fleet_override=False,
            bay_capacity_mode="g4_parallel_bays",
            fixed_layout_contract=True,
            unified_coord_mode={
                "off": "off", "strong_decoupled": "off",
                "h7_m0_bnb": "m0_bnb", "uok_rh": "uok_rh",
            }[config.physical_policy],
            deterministic_v400_budget=config.physical_policy != "off",
            uok_rh_config=(
                (config.uok_rh_config or {"enable_bay_guidance": False})
                if config.physical_policy == "uok_rh" else None
            ),
            decision_latency_mode=config.decision_latency_mode,
            decision_latency_s=config.decision_latency_s,
            enable_fast_cvcr_tx=False,
        )
        # The engine horizon is integer-rounded for legacy RunConfig compatibility;
        # delayed physical decisions still use the driver's exact finite cutoff.
        self.engine._physical_decision_cutoff_s = float(config.horizon_s)
        if config.physical_policy != "off":
            from .physical_policy import PhysicalPolicyBridge
            self._physical_policy_bridge = PhysicalPolicyBridge(
                config.physical_policy, self.physical_projection,
            )
            self.engine.attach_physical_policy(self._physical_policy_bridge)
        self.engine.calendar.audit_exclusive = True
        if config.enable_r3_charging:
            r3 = replace(config.r3_config or R3Config(), enabled=True)
            if scenario.scenario_id == "Workshop-F-100v2" and not r3.charger_resources:
                from amr_sched.rf_mars.workshop_v2_100agv import workshop_100v2_charger_resources

                r3 = replace(r3, charger_resources=workshop_100v2_charger_resources(scenario))
            self.engine.attach_r3_runtime(r3)
        self.capacities = {
            stage: int((config.bay_capacities or {}).get(
                stage,
                len(self.engine.topology.facilities.get("bogie" if stage.startswith("bogie_") else stage, ())) or 1,
            ))
            for stage in _CAPACITY_STAGES
        }
        for wagon in sorted(workload.wagons, key=lambda row: (row.release_s, row.id)):
            if wagon.release_s < config.horizon_s:
                self.engine._at(wagon.release_s, self._induct, wagon)

    @staticmethod
    def _physical_stage(stage: str) -> str:
        return "bogie" if stage.startswith("bogie_") else stage

    def _facilities_for(self, wagon: WagonSpec, index: int) -> dict[str, str]:
        result = {}
        for stage in ("disassembly", "assembly", "bogie", "wheelset", "coupler", "brake_valve"):
            bays = self.engine.topology.facilities.get(stage, ())
            if not bays:
                raise ValueError(f"Scenario has no physical facility for {stage}")
            result[stage] = bays[index % len(bays)]
        return result

    def _induct(self, spec: WagonSpec) -> None:
        now = float(self.engine.now)
        legs = self.ledger.induct_wagon(spec.id, now, self.contract)
        self.tracker.register_expected_bom_legs(
            spec.id,
            legs,
            batching_contract=self.config.batching_contract,
            evidence_tier=EVIDENCE_TIER_9PART,
        )
        index = len(self.wagons)
        registered = self.ledger.ownership.parts
        wagon_parts = tuple(part for part in registered.values() if part.wagon_id == spec.id)
        wagon = _WagonRuntime(
            spec,
            wagon_parts,
            legs,
            self._facilities_for(spec, index),
            record={
                "wagon_id": spec.id,
                "part_ids": [part.instance_id for part in wagon_parts],
                "release_s": float(spec.release_s),
                "inducted_s": now,
                "disassembly_start_s": None,
                "disassembly_end_s": None,
                "assembly_start_s": None,
                "completed_s": None,
                "turnaround_s": None,
                "within_3h": False,
            },
        )
        self.wagons[spec.id] = wagon
        self._enqueue(wagon, "disassembly", ())

    def _duration(self, wagon: _WagonRuntime, stage: str) -> float:
        if self.config.timing_profile == "T1_industry_timing":
            return float(T1_PER_PART_NOMINAL_S[stage])
        spec = wagon.spec
        if stage == "disassembly":
            return float(spec.disassembly_s)
        if stage == "assembly":
            return float(spec.assembly_s)
        if stage.startswith("bogie_"):
            branch = float(spec.service_s[0]) / 2.0
            fraction = BOGIE_FRACTIONS[
                ("bogie_disassemble", "bogie_core", "bogie_reassemble").index(stage)
            ]
            return max(1.0, branch * fraction)
        if stage == "wheelset":
            return max(1.0, float(spec.service_s[1]) / 4.0)
        if stage == "coupler":
            return max(1.0, float(spec.service_s[2]) / 2.0)
        return float(spec.service_s[3])

    def _enqueue(self, wagon: _WagonRuntime, stage: str, part_ids: tuple[str, ...]) -> None:
        marker = f"{stage}:{part_ids[0] if part_ids else wagon.spec.id}"
        if marker in wagon.queued:
            raise RuntimeError(f"Duplicate serialized operation {marker}")
        wagon.queued.add(marker)
        token = f"W{wagon.spec.id:05d}:{marker}"
        physical = self._physical_stage(stage)
        operation = _Operation(
            token,
            wagon.spec.id,
            stage,
            part_ids,
            wagon.facilities[physical],
            self._duration(wagon, stage),
        )
        self.operations[token] = operation
        self.queues[stage].append(token)
        if self.config.production_order_mode != "legacy":
            self.production_revision += 1
        self._pump(stage)

    def _materials_ready(self, operation: _Operation) -> bool:
        if operation.token in self.material_commits:
            return True
        demands: dict[str, int] = {}
        if operation.stage == "wheelset":
            demands = {"bearing": 1, "seal": 1}
        elif operation.stage == "bogie_reassemble":
            demands = {"brake_shoe": 2}
        if not demands:
            self.material_commits.add(operation.token)
            return True
        ready = True
        for sku, quantity in demands.items():
            hold_key = f"9part:{operation.token}:{sku}"
            if self.config.enable_wms_strict:
                success, request = self.wms.reserve_or_hold(
                    sku,
                    quantity,
                    subline=operation.stage,
                    workorder_id=f"WO-{operation.wagon_id:05d}",
                    hold_key=hold_key,
                    time_s=float(self.engine.now),
                    note=f"Serialized {operation.stage} for {operation.part_ids}",
                )
                if not success:
                    self.stockout_hold_keys.add(hold_key)
                    ready = False
                if request is not None:
                    self._schedule_replenishment(request)
            else:
                self.wms.record_transaction(
                    "PICK",
                    sku,
                    quantity,
                    subline=operation.stage,
                    workorder_id=f"WO-{operation.wagon_id:05d}",
                    time_s=float(self.engine.now),
                    note=f"Non-strict serialized pick {operation.token}",
                    strict=False,
                )
        if ready:
            self.material_commits.add(operation.token)
        return ready

    def _schedule_replenishment(self, request: Mapping[str, Any]) -> None:
        key = str(request["replenish_id"])
        if key in self.replenishment_events:
            return
        self.replenishment_events.add(key)
        self.engine._at(float(self.engine.now) + 60.0, self._complete_replenishment, dict(request))

    def _complete_replenishment(self, request: dict[str, Any]) -> None:
        self.wms.complete_replenishment(
            request["replenish_id"],
            request["sku"],
            request["qty"],
            time_s=float(self.engine.now),
            subline=str(request.get("subline") or "asrs_warehouse"),
        )
        if self.config.production_order_mode != "legacy":
            self.production_revision += 1
        self._pump_all()

    def _pump(self, stage: str) -> None:
        if self.config.production_order_mode != "legacy":
            self._pump_requested = True
            return
        queue = self.queues[stage]
        while queue and len(self.active[stage]) < self.capacities[stage]:
            operation = self.operations[queue[0]]
            if not self._materials_ready(operation):
                break
            queue.popleft()
            now = float(self.engine.now)
            start = float(self.calendar.next_open(now))
            finish = float(self.calendar.add_work(start, operation.duration_s))
            operation.started_s = start
            self.active[stage][operation.token] = finish
            if start != now:
                # A queue can only reach this branch when released during a closure.
                # Keep its bay reservation explicit by scheduling at the next opening.
                self.active[stage].pop(operation.token)
                queue.appendleft(operation.token)
                self.engine._at(start, self._pump, stage)
                break
            wagon = self.wagons[operation.wagon_id]
            if stage == "disassembly":
                wagon.record["disassembly_start_s"] = start
            elif stage == "assembly":
                wagon.record["assembly_start_s"] = start
            self._lease_bay_slot(operation)
            self.engine._at(finish, self._finish_operation, operation.token)

    def _lease_bay_slot(self, operation: _Operation) -> None:
        """Lease one stable stage slot until actual completion; never compact peers."""
        used = {
            self.operations[token].bay_slot
            for token in self.active.get(operation.stage, {})
            if token != operation.token and self.operations[token].bay_slot is not None
        }
        if operation.bay_slot is not None:
            if type(operation.bay_slot) is not int or not 0 <= operation.bay_slot < self.capacities[operation.stage]:
                raise RuntimeError(f"Invalid bay-slot lease for {operation.token}")
            if operation.bay_slot in used:
                raise RuntimeError(f"Duplicate bay-slot lease for {operation.token}")
            return
        for slot in range(self.capacities[operation.stage]):
            if slot not in used:
                operation.bay_slot = slot
                return
        raise RuntimeError(f"No physical bay slot available for {operation.token}")

    def _require_production_frontier(self) -> None:
        if self.config.production_order_mode == "legacy":
            raise RuntimeError("Production frontier requires an explicit production_order_mode")

    def inspect_production_frontier(self):
        """Return detached queue/readiness state without mutating WMS or production."""
        self._require_production_frontier()
        return inspect_frontier(self)

    def build_production_order(self, orders=None) -> ProductionOrderProposal:
        """Issue the sole outstanding generation for a full real-queue permutation."""
        self._require_production_frontier()
        return build_proposal(self, orders)

    def production_frontier_trace(self) -> dict[str, Any]:
        """Return detached deterministic choice and actual execution records."""
        return deepcopy(self._production_trace)

    def apply_production_order(
        self, proposal: ProductionOrderProposal,
    ) -> ProductionOrderApplication:
        """Atomically validate, permute, and start through real material/calendar guards."""
        frontier = proposal.frontier if isinstance(proposal, ProductionOrderProposal) else None
        decision = {
            "source": "api",
            "mode": "proposal",
            "decision_now_s": frontier.now_s if frontier is not None else None,
            "generation": getattr(proposal, "generation", None),
            "fifo_orders": (
                {stage: list(tokens) for stage, tokens in frontier.orders.items()}
                if frontier is not None else {}
            ),
            "selected_orders": (
                {stage: list(tokens) for stage, tokens in proposal.orders.items()}
                if isinstance(proposal, ProductionOrderProposal) else {}
            ),
        }
        if frontier is not None:
            decision["scores"] = {
                "coalesced_fifo": completion_sum_score(frontier, frontier.orders, self.calendar),
                "selected": completion_sum_score(frontier, proposal.orders, self.calendar),
            }
        return self._apply_production_order(proposal, decision)

    def _record_production_rejection(self, proposal: Any, reason: str) -> None:
        self._production_trace["rejections"].append({
            "generation": getattr(proposal, "generation", None),
            "time_s": float(self.engine.now),
            "reason": reason,
        })

    def _apply_production_order(
        self, proposal: ProductionOrderProposal, decision: dict[str, Any],
    ) -> ProductionOrderApplication:
        self._require_production_frontier()
        try:
            if (
                self.log_cursor != len(self.engine.event_log)
                or self.engine.dirty
                or (self.engine.events and self.engine.events[0][0] <= float(self.engine.now))
            ):
                raise ProductionOrderError("same-tick receipts and inductions are not drained")
            live = validate_proposal(self, proposal)
        except ProductionOrderError as exc:
            self._record_production_rejection(proposal, str(exc))
            raise

        operation_state = {
            token: (operation.started_s, operation.finished_s, operation.bay_slot)
            for token, operation in self.operations.items()
        }
        rollback = {
            "queues": {stage: deque(queue) for stage, queue in self.queues.items()},
            "active": {stage: dict(tokens) for stage, tokens in self.active.items()},
            "wms": self.wms.snapshot(),
            "material_commits": set(self.material_commits),
            "stockout_hold_keys": set(self.stockout_hold_keys),
            "replenishment_events": set(self.replenishment_events),
            "wagon_records": {key: dict(wagon.record) for key, wagon in self.wagons.items()},
            "events": list(self.engine.events),
            "event_sequence": self.engine._event_sequence,
            "announced_events": set(self.engine._announced_events),
            "dirty": self.engine.dirty,
            "revision": self.production_revision,
            "pump_requested": self._pump_requested,
            "trace_operations": deepcopy(self._production_trace["operations"]),
        }
        self._outstanding_generation = None
        self._applying_generation = proposal.generation
        try:
            if any(tuple(self.queues[stage]) != tokens for stage, tokens in proposal.orders.items()):
                for stage, tokens in proposal.orders.items():
                    self.queues[stage] = deque(tokens)
                self.production_revision += 1
            started: list[str] = []
            for stage in _CAPACITY_STAGES:
                if stage not in proposal.orders:
                    continue
                while self.queues[stage] and len(self.active[stage]) < self.capacities[stage]:
                    token = self._start_queued_operation(stage)
                    if token is None:
                        break
                    started.append(token)
            result = ProductionOrderApplication(
                proposal.generation, tuple(started),
                tuple(sorted(token for queue in self.queues.values() for token in queue)),
            )
        except Exception as exc:
            self.queues = defaultdict(deque, rollback["queues"])
            self.active = defaultdict(dict, rollback["active"])
            for token, (started_s, finished_s, bay_slot) in operation_state.items():
                operation = self.operations[token]
                operation.started_s, operation.finished_s, operation.bay_slot = (
                    started_s, finished_s, bay_slot,
                )
            self.wms.restore(rollback["wms"])
            self.material_commits = rollback["material_commits"]
            self.stockout_hold_keys = rollback["stockout_hold_keys"]
            self.replenishment_events = rollback["replenishment_events"]
            for key, record in rollback["wagon_records"].items():
                self.wagons[key].record.clear()
                self.wagons[key].record.update(record)
            self.engine.events = rollback["events"]
            self.engine._event_sequence = rollback["event_sequence"]
            self.engine._announced_events = rollback["announced_events"]
            self.engine.dirty = rollback["dirty"]
            self.production_revision = rollback["revision"]
            self._pump_requested = rollback["pump_requested"]
            self._production_trace["operations"] = rollback["trace_operations"]
            self._record_production_rejection(proposal, f"rolled back guarded start: {exc}")
            raise ProductionStartError(
                f"Guarded production start failed and was rolled back: {exc}"
            ) from exc
        finally:
            self._applying_generation = None

        decision.update({
            "schema_version": PRODUCTION_FRONTIER_SCHEMA,
            "proposal_revision": live.production_revision,
            "applied_revision": self.production_revision,
            "queue_digest": live.queue_digest,
            "wms_revision": live.wms_revision,
            "applied": True,
            "started_tokens": list(result.started_tokens),
            "queued_tokens": list(result.queued_tokens),
        })
        self._production_trace["decisions"].append(decision)
        return result

    def _start_queued_operation(self, stage: str) -> str | None:
        queue = self.queues[stage]
        if not queue or len(self.active[stage]) >= self.capacities[stage]:
            return None
        now = float(self.engine.now)
        if not self.calendar.is_open(now):
            return None
        token = queue[0]
        operation = self.operations[token]
        if (
            operation.stage != stage or operation.finished_s is not None
            or operation.started_s is not None or token in self.active[stage]
            or list(queue).count(token) != 1
        ):
            raise RuntimeError(f"Invalid queued start state for {token}")
        if not self._materials_ready(operation):
            return None
        self._lease_bay_slot(operation)
        queue.popleft()
        finish = float(self.calendar.add_work(now, operation.duration_s))
        operation.started_s = now
        self.active[stage][token] = finish
        wagon = self.wagons[operation.wagon_id]
        if stage == "disassembly":
            wagon.record["disassembly_start_s"] = now
        elif stage == "assembly":
            wagon.record["assembly_start_s"] = now
        self.engine._at(finish, self._finish_operation, token)
        self.production_revision += 1
        slot = operation.bay_slot
        self._production_trace["operations"].setdefault(token, {}).update({
            "token": token,
            "choice_generation": self._applying_generation,
            "actual_start_s": now,
            "actual_finish_s": None,
            "bay_slot": f"bay:{stage}:shared#s{slot}",
        })
        return token

    def _request_pump_after_closure(self) -> None:
        self._closure_event_s = None
        self._pump_requested = True

    def _review_and_pump(self) -> None:
        if self.config.production_order_mode == "legacy" or not self._pump_requested:
            return
        self._pump_requested = False
        frontier = inspect_frontier(self)
        if not any(frontier.orders.values()):
            return
        fifo = policy_orders(frontier, "coalesced_fifo")
        selected = policy_orders(frontier, self.config.production_order_mode)
        decision = {
            "source": "coalesced_review",
            "mode": self.config.production_order_mode,
            "decision_now_s": frontier.now_s,
            "fifo_orders": {stage: list(tokens) for stage, tokens in fifo.items()},
            "selected_orders": {stage: list(tokens) for stage, tokens in selected.items()},
            "scores": {
                "coalesced_fifo": completion_sum_score(frontier, fifo, self.calendar),
                "selected": completion_sum_score(frontier, selected, self.calendar),
            },
            "choice": {
                "rule": self.config.production_order_mode,
                "changed_stages": [
                    stage for stage in fifo if fifo[stage] != selected[stage]
                ],
                "material_stages_fifo": True,
                "facility_assignments_changed": False,
                "transport_assignments_changed": False,
            },
        }
        proposal = build_proposal(self, selected)
        decision["generation"] = proposal.generation
        self._apply_production_order(proposal, decision)
        if not frontier.calendar_open and self._closure_event_s is None:
            self._closure_event_s = frontier.next_open_s
            self.engine._at(frontier.next_open_s, self._request_pump_after_closure)

    def _pump_all(self) -> None:
        for stage in _CAPACITY_STAGES:
            self._pump(stage)

    def _finish_operation(self, token: str) -> None:
        operation = self.operations[token]
        stage = operation.stage
        if self.config.production_order_mode != "legacy" and token not in self.active[stage]:
            raise RuntimeError(f"Duplicate or uncommitted finish for {token}")
        finish = self.active[stage].pop(token)
        operation.finished_s = finish
        self.busy_intervals[stage].append((operation.facility, float(operation.started_s), finish))
        if self.config.production_order_mode != "legacy":
            slot = operation.bay_slot
            self._production_trace["operations"].setdefault(token, {}).update({
                "token": token,
                "actual_finish_s": finish,
                "bay_slot": f"bay:{stage}:shared#s{slot}",
            })
            self.production_revision += 1
        operation.bay_slot = None
        wagon = self.wagons[operation.wagon_id]
        now = float(self.engine.now)
        ownership = self.ledger.ownership
        if stage == "disassembly":
            wagon.record["disassembly_end_s"] = now
            direct = tuple(
                part.instance_id
                for part in wagon.parts
                if part.kind != "wheelset" or self.config.process_topology_mode == "flat_4branch"
            )
            ownership.disassemble(direct, now)
            for leg in wagon.legs:
                if leg.phase == "outbound":
                    self._release_leg(wagon, leg)
        elif stage == "bogie_disassemble":
            bogie_id = operation.part_ids[0]
            children = tuple(part.instance_id for part in wagon.parts if part.parent_id == bogie_id)
            ownership.disassemble(children, now)
            for leg in wagon.legs:
                if leg.phase == "nested_outbound" and leg.parent_id == bogie_id:
                    self._release_leg(wagon, leg)
            self._enqueue(wagon, "bogie_core", (bogie_id,))
        elif stage == "bogie_core":
            bogie_id = operation.part_ids[0]
            ownership.service((bogie_id,), now)
            if self.config.process_topology_mode == "nested_blocks":
                self._maybe_reassemble_bogie(wagon, bogie_id)
            else:
                self._release_ready_returns(wagon)
        elif stage in {"wheelset", "coupler", "brake_valve"}:
            ownership.service(operation.part_ids, now)
            wagon.serviced.update(operation.part_ids)
            self._release_ready_returns(wagon)
        elif stage == "bogie_reassemble":
            bogie_id = operation.part_ids[0]
            ownership.reassemble_bogie(wagon.spec.id, bogie_id, now)
            self._release_ready_returns(wagon)
        elif stage == "assembly":
            ownership.reassemble_wagon(wagon.spec.id, now)
            turnaround = now - float(wagon.spec.release_s)
            wagon.record.update(
                completed_s=now,
                turnaround_s=turnaround,
                within_3h=turnaround <= TURNAROUND_TARGET_S,
            )
            self.completed += 1
        else:
            raise RuntimeError(f"Unknown serialized stage {stage}")
        self._pump(stage)

    def _release_ready_returns(self, wagon: _WagonRuntime) -> None:
        for leg in wagon.legs:
            if leg.leg_key in self.released_keys or leg.phase not in {"return", "nested_return"}:
                continue
            if all(self.ledger.ownership.state_of(part_id) == "SERVICED" for part_id in leg.part_ids):
                self._release_leg(wagon, leg)

    def _release_leg(self, wagon: _WagonRuntime, leg: ExpectedLegSpec) -> None:
        if leg.leg_key in self.released_keys:
            raise RuntimeError(f"Expected leg released twice: {leg.leg_key}")
        now = float(self.engine.now)
        if leg.phase == "outbound":
            origin = wagon.facilities["disassembly"]
            destination = wagon.facilities[leg.kind]
        elif leg.phase == "nested_outbound":
            origin = wagon.facilities["bogie"]
            destination = wagon.facilities["wheelset"]
        elif leg.phase == "nested_return":
            origin = wagon.facilities["wheelset"]
            destination = wagon.facilities["bogie"]
        else:
            origin = wagon.facilities[leg.kind]
            destination = wagon.facilities["assembly"]
        job = _BomTransport(
            id=len(self.engine.jobs),
            component=leg.kind,
            origin=origin,
            destination=destination,
            released_s=now,
            due_s=float(wagon.spec.release_s + TURNAROUND_TARGET_S),
            phase=leg.phase,
            wagon=None,
            leg_key=leg.leg_key,
            payload_units=leg.payload_units,
        )
        self.ledger.record_job_released(leg.leg_key, str(job.id), now)
        self.tracker.record_bom_leg_released(leg.leg_key, job_id=job.id, time_s=now)
        self.released_keys.add(leg.leg_key)
        self.job_legs[job.id] = leg
        self.engine.jobs.append(job)
        self.engine.pending[job.id] = job
        self.engine.dirty = True

    def _maybe_reassemble_bogie(self, wagon: _WagonRuntime, bogie_id: str) -> None:
        if self.ledger.ownership.can_reassemble_bogie(wagon.spec.id, bogie_id):
            marker = f"bogie_reassemble:{bogie_id}"
            if marker not in wagon.queued:
                self._enqueue(wagon, "bogie_reassemble", (bogie_id,))

    def _maybe_assemble(self, wagon: _WagonRuntime) -> None:
        marker = f"assembly:{wagon.spec.id}"
        if marker not in wagon.queued and self.ledger.ownership.can_reassemble_wagon(wagon.spec.id):
            self._enqueue(wagon, "assembly", ())

    def _on_pickup(self, job_id: int, agent_id: int, time_s: float) -> None:
        if job_id in self.observed_pickups:
            return
        self.observed_pickups.add(job_id)
        leg = self.job_legs[job_id]
        if self._physical_policy_bridge is not None:
            self._physical_policy_bridge.record_receipt(
                "picked", job_id, agent_id, time_s, leg,
            )
        agent = self.engine.agents[agent_id]
        parts = tuple(self.ledger.ownership.part(part_id) for part_id in leg.part_ids)
        self.contract.validate_batch(parts, agent.vehicle)
        carrier = f"AGV:{agent_id}"
        self.ledger.ownership.dispatch(leg.part_ids, carrier, leg.leg_key, time_s)

    def _on_delivery(self, job_id: int, agent_id: int, time_s: float) -> None:
        if job_id in self.observed_deliveries:
            return
        if job_id not in self.observed_pickups:
            raise RuntimeError(f"Delivery without pickup for job {job_id}")
        self.observed_deliveries.add(job_id)
        leg = self.job_legs[job_id]
        if self._physical_policy_bridge is not None:
            self._physical_policy_bridge.record_receipt(
                "delivered", job_id, agent_id, time_s, leg,
            )
        wagon = self.wagons[leg.wagon_id]
        agent = self.engine.agents[agent_id]
        holder = (
            leg.parent_id
            if leg.phase == "nested_return"
            else "assembly" if leg.phase == "return" else None
        )
        self.ledger.ownership.deliver(leg.part_ids, time_s, holder_id=holder)
        carrier = f"AGV:{agent_id}"
        self.ledger.record_verified_delivery(
            leg.leg_key,
            str(job_id),
            carrier,
            f"9part-receipt:{job_id}",
            time_s,
            vehicle_class=agent.vehicle,
        )
        self.tracker.record_bom_leg_delivered(
            leg.leg_key,
            job_id=job_id,
            carrier_id=carrier,
            time_s=time_s,
            part_ids=leg.part_ids,
        )
        if leg.phase in {"outbound", "nested_outbound"}:
            for part_id in leg.part_ids:
                part = self.ledger.ownership.part(part_id)
                if part.kind == "bogie":
                    stage = (
                        "bogie_disassemble"
                        if self.config.process_topology_mode == "nested_blocks"
                        else "bogie_core"
                    )
                else:
                    stage = part.kind
                self._enqueue(wagon, stage, (part_id,))
        elif leg.phase == "nested_return":
            self._maybe_reassemble_bogie(wagon, leg.parent_id)
        self._maybe_assemble(wagon)

    def _consume_engine_log(self) -> None:
        rows = self.engine.event_log[self.log_cursor :]
        self.log_cursor = len(self.engine.event_log)
        for row in rows:
            if len(row) < 4 or row[1] not in {"picked", "delivered"}:
                continue
            time_s, milestone, job_id, agent_id = row[:4]
            if job_id not in self.job_legs:
                continue
            if milestone == "picked":
                self._on_pickup(job_id, agent_id, float(time_s))
            else:
                self._on_delivery(job_id, agent_id, float(time_s))

    def physical_projection(self) -> PhysicalShopProjection:
        """Return an immutable, read-only C0 view at the current actual tick."""
        from .physical_projection import project_physical_shop

        return project_physical_shop(self)

    def run(self) -> Physical9PartReport:
        while True:
            if (
                len(self.wagons) == len(self.eligible_wagon_ids)
                and self.completed == len(self.eligible_wagon_ids)
            ):
                # Do not advance unrelated idle/calendar events after real work closes.
                break
            next_event = self.engine.next_event_s
            if next_event is None or next_event > self.config.horizon_s:
                # Account for work in progress between the last event and cutoff.
                self.engine._advance_clock(self.config.horizon_s)
                break
            self.engine._advance_to(next_event)
            self._consume_engine_log()
            if self.engine.dirty:
                self.engine._settle()
                self._consume_engine_log()
            self._review_and_pump()
            if next_event >= self.config.horizon_s:
                break
        return self._report()

    def _report(self) -> Physical9PartReport:
        reconciliation = self.ledger.reconcile()
        conservation = reconciliation["conservation"]
        completed_records = [
            w.record for w in self.wagons.values()
            if w.record["completed_s"] is not None and w.record["completed_s"] <= self.config.horizon_s
        ]
        turns = [float(row["turnaround_s"]) for row in completed_records]
        within = sum(bool(row["within_3h"]) for row in completed_records)
        deducted = {"bearing": 0, "seal": 0, "brake_shoe": 0}
        for transaction in self.wms.list_transactions():
            if transaction["tx_type"] in {"PICK", "CONSUME"} and transaction["sku"] in deducted:
                deducted[transaction["sku"]] += int(transaction.get("qty_actual", transaction["qty"]))
        unfinished = self.completed < len(self.eligible_wagon_ids)
        observed_end = (
            float(self.config.horizon_s)
            if unfinished
            else max(
                (float(row["completed_s"]) for row in completed_records),
                default=min(float(self.engine.now), float(self.config.horizon_s)),
            )
        )
        open_s = float(self.calendar.overlap(0.0, observed_end)) if observed_end > 0 else 0.0
        utilization = {}
        busy_open = {}
        open_bay = {}
        for stage in _CAPACITY_STAGES:
            active_intervals = [
                (self.operations[token].facility, float(self.operations[token].started_s), finish)
                for token, finish in self.active[stage].items()
                if self.operations[token].started_s is not None
            ]
            busy = float(sum(
                self.calendar.overlap(max(0.0, start), min(observed_end, end))
                for _, start, end in (*self.busy_intervals[stage], *active_intervals)
                if max(0.0, start) < min(observed_end, end)
            ))
            denominator = float(self.capacities[stage] * open_s)
            busy_open[stage] = busy
            open_bay[stage] = denominator
            utilization[stage] = busy / denominator if denominator else 0.0
        operation_counts = {
            stage: sum(
                operation.stage == stage
                and operation.finished_s is not None
                and operation.finished_s <= observed_end
                for operation in self.operations.values()
            )
            for stage in _CAPACITY_STAGES
        }
        receipts = reconcile_physical_receipts(
            wagon_ids=self.wagons,
            completed_wagon_ids=(row["wagon_id"] for row in completed_records),
            contract=self.contract,
            facilities_by_wagon={wagon_id: wagon.facilities for wagon_id, wagon in self.wagons.items()},
            jobs=self.engine.jobs,
            job_legs=self.job_legs,
            event_log=self.engine.event_log,
            ledger=self.ledger,
            observation_cutoff_s=observed_end,
        )
        wagon_records = []
        for wagon in self.wagons.values():
            record = dict(wagon.record)
            receipt = receipts["per_wagon"][str(wagon.spec.id)]
            for key in (
                "expected_legs_count", "released_legs_count", "verified_agv_legs_count",
                "unreleased_legs_count", "released_unfinished_legs_count",
                "released_unstarted_legs_count", "in_transit_legs_count", "invalid_legs_count",
            ):
                record[key] = receipt[key]
            record["completed_operations_count"] = sum(
                operation.wagon_id == wagon.spec.id
                and operation.finished_s is not None
                and operation.finished_s <= observed_end
                for operation in self.operations.values()
            )
            record["receipt_status"] = (
                "invalid" if receipt["invalid_legs_count"]
                else "completed" if receipt["completed"]
                else "open"
            )
            wagon_records.append(record)
        battery = self.engine.r3_projection().get("battery") if self.config.enable_r3_charging else None
        return Physical9PartReport(
            scenario_id=self.scenario.scenario_id,
            bom_granularity="per_instance_9part",
            evidence_tier=EVIDENCE_TIER_9PART,
            timing_tier=self.config.timing_profile,
            batching_contract=self.config.batching_contract,
            process_topology_mode=self.config.process_topology_mode,
            legs_per_wagon=len(next(iter(self.wagons.values())).legs) if self.wagons else (
                18 if self.config.batching_contract == "single_part" else 12
            ),
            wagons_inducted=len(self.wagons),
            wagons_completed=self.completed,
            wagons_within_3h=within,
            within_3h_rate=within / len(completed_records) if completed_records else None,
            mean_turnaround_s=sum(turns) / len(turns) if turns else None,
            max_turnaround_s=max(turns) if turns else None,
            expected_legs_count=receipts["expected_legs_count"],
            released_legs_count=receipts["released_legs_count"],
            verified_agv_legs_count=receipts["verified_agv_legs_count"],
            agv_required_coverage_pct=receipts["agv_required_coverage_pct"],
            ownership_violations=conservation["ownership_violations"],
            genealogy_violations=conservation["genealogy_violations"],
            unmatched_parts=conservation["unmatched_parts"],
            collisions=int(self.engine.collisions),
            exclusive_violations=int(self.engine.exclusive_violations),
            deadlocks=len(self.engine.monitor.deadlocks),
            wms_expected_consumables=dict(reconciliation["wms_expected_consumables"]),
            wms_deducted_consumables=deducted,
            wms_stockout_holds=len(self.stockout_hold_keys),
            battery_summary=battery,
            battery_acceptance=_battery_acceptance(battery),
            subline_reconciliation=self.tracker.to_dict(),
            stage_utilization=utilization,
            wagon_records=tuple(wagon_records),
            wagons_eligible=len(self.eligible_wagon_ids),
            wagons_incomplete=len(self.wagons) - self.completed,
            observed_end_s=observed_end,
            observation_open_seconds=open_s,
            stage_busy_open_seconds=busy_open,
            stage_open_bay_seconds=open_bay,
            completed_operation_counts=operation_counts,
            physical_receipts=receipts,
            production_order_trace=(
                self.production_frontier_trace()
                if self.config.production_order_mode != "legacy" else None
            ),
            physical_policy_trace=(
                self._physical_policy_bridge.to_dict()
                if self._physical_policy_bridge is not None else None
            ),
        )


def run_9part_physical_simulation(
    scenario: str | ScenarioSpec,
    workload: Workload,
    config: Physical9PartConfig = Physical9PartConfig(),
) -> Physical9PartReport:
    """Execute every inducted wagon through the complete serialized physical lifecycle."""
    if not isinstance(workload, Workload):
        raise ValueError("workload must be a Workload")
    if not isinstance(config, Physical9PartConfig):
        raise ValueError("config must be a Physical9PartConfig")
    spec = load_scenario(scenario) if isinstance(scenario, str) else scenario
    if not isinstance(spec, ScenarioSpec):
        raise ValueError("scenario must be a scenario ID or ScenarioSpec")
    driver = _Physical9PartDriver(spec, workload, config)
    jobs = {}
    enable_delivery_kpis(driver.engine, jobs, 0.0, config.horizon_s)
    report = driver.run()
    for job_id, leg in driver.job_legs.items():
        jobs[job_id] = {
            "leg_key": leg.leg_key,
            "wagon_release_s": driver.wagons[leg.wagon_id].spec.release_s,
        }
    receipts = report.physical_receipts
    all_delivered = (
        receipts["valid"] and report.wagons_inducted == report.wagons_eligible
        and report.verified_agv_legs_count == report.expected_legs_count
    )
    kpis = finalize_delivery_kpis(
        driver.engine, jobs, 0.0, config.horizon_s,
        full_production_closed=all_delivered and report.wagons_incomplete == 0,
    )
    # The released-job cohort can close while further BOM legs are still owed.
    kpis["all_required_delivery_elapsed_s"] = kpis["makespan_seconds"] if all_delivered else None
    kpis["all_required_delivery_reason"] = (
        kpis["delivery"]["elapsed_reason"] if all_delivered else "outstanding or invalid BOM receipts"
    )
    return replace(report, delivery_kpis=kpis)


def compute_9part_capacity_bounds(
    bay_capacities: Mapping[str, int],
    *,
    shift_hours: int = 16,
    batching_contract: str = "single_part",
    timing_profile: str = "T1_industry_timing",
) -> dict[str, Any]:
    """Compute exact work-content ceilings and the minimum 50-wagon bay vector.

    Ceilings include processing work only (no fabricated transport time).  The
    separate critical-path lower bound assumes parallel serialized branches and is
    therefore a valid optimistic single-wagon turnaround bound.
    """
    if not isinstance(bay_capacities, Mapping) or set(bay_capacities) - set(_CAPACITY_STAGES):
        raise ValueError("bay_capacities must contain only known capacity stages")
    if any(type(value) is not int or value < 1 for value in bay_capacities.values()):
        raise ValueError("Every bay capacity must be a positive integer")
    calendar = ShiftCalendar.preset(shift_hours)
    if batching_contract not in {"single_part", "legal_carrier_batched"}:
        raise ValueError("Unknown batching_contract")
    if timing_profile not in {"T1_industry_timing", "F1_default"}:
        raise ValueError("Unknown timing_profile")
    # F1_default has no workload argument here; its deterministic bound therefore
    # uses the authored nominal Stage-G defaults rather than a random work sample.
    work = dict(T1_PER_PART_NOMINAL_S) if timing_profile == "T1_industry_timing" else {
        "disassembly": 540.0,
        "bogie_disassemble": 240.0,
        "bogie_core": 240.0,
        "bogie_reassemble": 320.0,
        "wheelset": 337.5,
        "coupler": 525.0,
        "brake_valve": 750.0,
        "assembly": 720.0,
    }
    multipliers = {
        "disassembly": 1,
        "bogie_disassemble": 2,
        "bogie_core": 2,
        "bogie_reassemble": 2,
        "wheelset": 4,
        "coupler": 2,
        "brake_valve": 1,
        "assembly": 1,
    }
    per_wagon = {stage: float(work[stage] * multipliers[stage]) for stage in _CAPACITY_STAGES}
    open_s = float(calendar.overlap(0.0, 86400.0))
    bays = {stage: int(bay_capacities.get(stage, 1)) for stage in _CAPACITY_STAGES}
    ceilings = {
        stage: int(floor((bays[stage] * open_s + 1e-9) / per_wagon[stage]))
        for stage in _CAPACITY_STAGES
    }
    bottleneck = min(_CAPACITY_STAGES, key=lambda stage: (ceilings[stage], _CAPACITY_STAGES.index(stage)))
    minimum = {
        stage: max(1, int(ceil((50.0 * per_wagon[stage] - 1e-9) / open_s)))
        for stage in _CAPACITY_STAGES
    }
    expansion = {stage: max(0, minimum[stage] - bays[stage]) for stage in _CAPACITY_STAGES}
    branch_bound = max(
        # Bogie teardown releases both the core and its child wheelsets.
        # Unlimited parallel bays and zero transport give a lower bound.
        work["bogie_disassemble"] + max(work["bogie_core"], work["wheelset"]) + work["bogie_reassemble"],
        work["coupler"],
        work["brake_valve"],
    )
    minimum_turnaround = float(work["disassembly"] + branch_bound + work["assembly"])
    stage_rows = {
        stage: {
            "bay_count": bays[stage],
            "work_s_per_wagon": per_wagon[stage],
            "available_bay_seconds": bays[stage] * open_s,
            "wagon_ceiling": ceilings[stage],
            "minimum_bays_for_50": minimum[stage],
            "additional_bays_for_50": expansion[stage],
        }
        for stage in _CAPACITY_STAGES
    }
    target_feasible = all(ceilings[stage] >= 50 for stage in _CAPACITY_STAGES) and minimum_turnaround <= open_s
    return {
        "evidence_tier": EVIDENCE_TIER_9PART,
        "timing_tier": timing_profile,
        "batching_contract": batching_contract,
        "legs_per_wagon": 18 if batching_contract == "single_part" else 12,
        "shift_hours": shift_hours,
        "open_seconds": open_s,
        "work_content_s_per_wagon": per_wagon,
        "bay_capacities": bays,
        "stage_ceilings_wagons": ceilings,
        "stage_bounds": stage_rows,
        "bottleneck_stage": bottleneck,
        "bottleneck_wagons_per_shift": ceilings[bottleneck],
        "minimum_single_wagon_turnaround_s": minimum_turnaround,
        "target_wagons_per_day": 50,
        "minimum_bay_vector_for_50_wagons": minimum,
        "minimum_bay_expansion_for_50_wagons": expansion,
        "additional_bays_required": sum(expansion.values()),
        "target_feasible_with_input": target_feasible,
        "target_feasible_with_minimum_vector": minimum_turnaround <= open_s,
        "bound_scope": "deterministic_processing_work_content_plus_optimistic_critical_path",
    }


__all__ = (
    "T1_PER_PART_NOMINAL_S",
    "Physical9PartConfig",
    "Physical9PartReport",
    "compute_9part_capacity_bounds",
    "run_9part_physical_simulation",
)
