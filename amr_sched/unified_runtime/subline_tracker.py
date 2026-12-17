"""Track component subline milestones and ASRS activity for KPI1."""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import isfinite
from typing import Any

from .models import plain

SUBLINES = ("bogie", "wheelset", "coupler", "brake_valve")
ASRS_WAREHOUSE = "asrs_warehouse"
NDT_REWORK_CONDITION = "NDT_FAIL_REPAIRABLE_AND_BELOW_CAP"

_TRACKED_SUBLINES = (*SUBLINES, ASRS_WAREHOUSE)
_SUBLINE_METRICS = (
    "disassembled",
    "outbound_agv",
    "ops_completed",
    "rework_events",
    "return_agv",
    "assembled",
    "serial_holds",
    "pool_substitutions",
    "asrs_transfers",
)
_CONSUMABLES = frozenset({"bearing", "seal", "brake_shoe", "consumable_pallet"})
_FIXTURES = frozenset({"bogie_cradle", "wheelset_saddle", "coupler_dual_cradle", "brake_valve_tray"})
_FINISHED_GOODS = frozenset({"wagon_assembled", "wagon_overhauled"})


def _synthetic_g4() -> dict[str, list[dict[str, Any]]]:
    stations = [
        {"id": station, "calendar_s": [[0, 86400]], "interchangeable_group": None}
        for station in ("mainline", *_TRACKED_SUBLINES)
    ]
    operations = []
    guards = []

    def add_operations(station: str, specs: tuple[tuple[str, int], ...], prefix: str = "") -> None:
        operations.extend(
            {"id": prefix + op, "duration_s": duration, "eligibility": "serial", "station_ids": [station]}
            for op, duration in specs
        )

    add_operations("mainline", (("induction", 60), ("mainline_teardown", 600),
                                ("mainline_assembly", 600), ("wagon_release", 60)))
    for subline in ("wheelset", "bogie"):
        add_operations(ASRS_WAREHOUSE, (
            (f"warehouse_pick_{subline}", 30),
            (f"consumables_to_{subline}", 90),
            (f"consumables_to_{subline}__empty_return", 90),
        ))
    for bogie in (1, 2):
        add_operations("bogie", (("to_bogie", 90), ("disassemble", 300), ("core_service", 600),
                                 ("reassemble", 300), ("to_mainline", 90)), f"bogie_{bogie}__")
        for wheelset in (1, 2):
            prefix = f"bogie_{bogie}_wheelset_{wheelset}__"
            add_operations("wheelset", (
                ("to_wheelset", 90), ("identify_open", 120), ("prepare_ndt", 120), ("ndt", 180),
                ("profile_lathe", 300), ("wipe_grease", 120), ("bearing_press", 180),
                ("finish", 120), ("to_bogie", 90),
            ), prefix)
            guards.append({
                "condition": NDT_REWORK_CONDITION,
                "max_visits": 1,
                "source": prefix + "ndt",
                "target": prefix + "prepare_ndt",
            })
    add_operations("coupler", (("to_coupler", 90), ("overhaul", 600), ("to_mainline", 90)),
                   "coupler_batch__")
    add_operations("brake_valve", (("to_valve", 90), ("overhaul", 600), ("to_mainline", 90)),
                   "valve_tray__")
    return {"stations": stations, "operations": operations, "rework_guards": guards}


_DEFAULT_G4 = _synthetic_g4()
_DEFAULT_ITEMS = tuple({"id": sku, "unit": "unit"} for sku in sorted({
    *_CONSUMABLES, *_FIXTURES, *_FINISHED_GOODS,
    "bogie", "bogie_residual_core", "bogie_serviced_core", "coupler_draft_gear", "valve_pallet",
    "wagon_as_received", "wagon_body", "wagon_identified", "wheelset", "worn_bearing",
    "worn_brake_shoe", "worn_seal",
}))


def _rows(group: Mapping[str, Any], key: str, default: Any) -> Any:
    rows = group.get(key)
    return plain(default if rows is None else rows)


def subline_kitting_policy(kitting_mode: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return the serial-matched and pooled component sublines in dispatch order."""
    mode = (kitting_mode.value if hasattr(kitting_mode, "value") else str(kitting_mode)).strip().lower().replace("-", "_")
    if mode in {"interchangeable_pool", "pool", "pooled", "pooled_kitting", "pool_substitution"}:
        return (), SUBLINES
    if mode in {"hybrid_kitting", "hybrid", "mixed"}:
        return SUBLINES[:2], SUBLINES[2:]
    return SUBLINES, ()


def _asrs_metric(kind: str, sku: str, fixture_sku: str | None) -> str | None:
    kind = kind.strip().lower().replace("-", "_").replace(" ", "_")
    if kind in {"consumable", "consumables", "consumable_transfer"}:
        return "consumable_transfers"
    if kind in {"empty_return", "empty_fixture", "empty_fixture_return", "fixture_return", "return_empty"}:
        return "empty_fixture_returns"
    if kind in {"finished_goods", "finished_goods_putaway"}:
        return "finished_goods_putaways"
    if kind in {"return", "putaway"} and (sku in _FIXTURES or fixture_sku in _FIXTURES):
        return "empty_fixture_returns"
    if kind in {"putaway", "asrs_putaway"} and sku in _FINISHED_GOODS:
        return "finished_goods_putaways"
    if sku in _CONSUMABLES:
        return "consumable_transfers"
    return None


@dataclass(frozen=True)
class _Milestone:
    metric: str
    subline: str | None
    time_s: float
    details: tuple[tuple[str, str | int | float | None], ...]


@dataclass(frozen=True)
class SublineSnapshot:
    """Immutable checkpoint of the tracker policies and recorded milestones."""

    kitting_mode: str
    milestones: tuple[_Milestone, ...]
    required_transfers: tuple[tuple[str, dict[str, Any]], ...] = ()
    verified_deliveries: tuple[tuple[str, dict[str, Any]], ...] = ()
    completed_wagons: tuple[str, ...] = ()
    operation_intervals: tuple[dict[str, Any], ...] = ()
    expected_bom_transfers: tuple[tuple[str, dict[str, Any]], ...] = ()
    max_rework_visits: int = 1
    rework_caps: tuple[tuple[str, int], ...] = ()
    # Opt-in serialized nine-part demand; defaults preserve legacy snapshots.
    expected_bom_legs: tuple[tuple[str, dict[str, Any]], ...] = ()
    released_bom_legs: tuple[tuple[str, dict[str, Any]], ...] = ()
    delivered_bom_legs: tuple[tuple[str, dict[str, Any]], ...] = ()
    expected_bom_wagons: tuple[tuple[int, dict[str, Any]], ...] = ()


class SublineTracker:
    """Record component overhaul and warehouse activity for a scenario."""

    covered_sublines = SUBLINES
    subline_kitting_policy = staticmethod(subline_kitting_policy)

    def __init__(
        self,
        scenario: Any = None,
        kitting_mode: str | None = None,
        *,
        runtime_bundle: Mapping[str, Any] | None = None,
        max_rework_visits: int = 1,
    ) -> None:
        if type(max_rework_visits) is not int or max_rework_visits < 1:
            raise ValueError("max_rework_visits must be an integer >= 1")
        self.max_rework_visits = max_rework_visits
        if runtime_bundle is None:
            runtime_bundle = getattr(scenario, "runtime_bundle", scenario)
        bundle = runtime_bundle or {}
        g4 = bundle.get("G4") or {}
        g5 = bundle.get("G5") or {}
        self._stations = _rows(g4, "stations", _DEFAULT_G4["stations"])
        self._operations = {row["id"]: row for row in _rows(g4, "operations", _DEFAULT_G4["operations"])}
        self._items = _rows(g5, "items", _DEFAULT_ITEMS)
        self._rework_caps: dict[str, int] = {}
        for row in _rows(g4, "rework_guards", _DEFAULT_G4["rework_guards"]):
            if row["condition"] == NDT_REWORK_CONDITION:
                source = row["source"]
                cap = min(self.max_rework_visits, max(0, int(row["max_visits"])))
                if g4.get("rework_guards") is None:
                    cap = self.max_rework_visits
                self._rework_caps[source] = max(cap, self._rework_caps.get(source, 0))

        raw_mode = kitting_mode or getattr(scenario, "kitting_mode", None) or "SERIAL_MATCHED"
        self.kitting_mode = raw_mode.value if hasattr(raw_mode, "value") else str(raw_mode)
        self._catalog_ops: dict[str, list[str]] = {subline: [] for subline in _TRACKED_SUBLINES}
        for op_id, operation in self._operations.items():
            subline = self._operation_subline(op_id, operation)
            if subline is not None:
                self._catalog_ops[subline].append(op_id)
        self._reset_activity()

    @staticmethod
    def _operation_subline(op_id: str, operation: Mapping[str, Any]) -> str | None:
        if op_id.startswith("warehouse_pick_"):
            return ASRS_WAREHOUSE
        for subline, marker in (("wheelset", "wheelset"), ("bogie", "bogie"), ("coupler", "coupler"),
                                ("brake_valve", "brake_valve"), ("brake_valve", "valve_tray"),
                                (ASRS_WAREHOUSE, "asrs")):
            if marker in op_id:
                return subline
        return next((station for station in operation["station_ids"] if station in _TRACKED_SUBLINES), None)

    def _reset_activity(self) -> None:
        self._milestones: list[_Milestone] = []
        self._counts: dict[str, Counter[str]] = {subline: Counter() for subline in _TRACKED_SUBLINES}
        self._g4_ops = {subline: dict.fromkeys(ops) for subline, ops in self._catalog_ops.items()}
        self._asrs_counts: Counter[str] = Counter()
        self._rework_visits: Counter[str] = Counter()
        self._ndt_sources: dict[str, tuple[str, str]] = {}
        self._required_transfers: dict[str, dict[str, Any]] = {}
        self._verified_deliveries: dict[str, dict[str, Any]] = {}
        self._completed_wagons: set[str] = set()
        self._operation_intervals: list[dict[str, Any]] = []
        self._expected_bom_transfers: dict[str, dict[str, Any]] = {}
        self._expected_bom_legs: dict[str, dict[str, Any]] = {}
        self._released_bom_legs: dict[str, dict[str, Any]] = {}
        self._delivered_bom_legs: dict[str, dict[str, Any]] = {}
        self._expected_bom_wagons: dict[int, dict[str, Any]] = {}

    @property
    def serial_matched_sublines(self) -> tuple[str, ...]:
        return self.subline_kitting_policy(self.kitting_mode)[0]

    @property
    def pooled_sublines(self) -> tuple[str, ...]:
        return self.subline_kitting_policy(self.kitting_mode)[1]

    def operation_duration_s(self, op_id: str, default: float = 0.0) -> float:
        operation = self._operations.get(op_id)
        return float(operation["duration_s"]) if operation is not None else default

    def rework_cap(self, source_op: str | None = None) -> int:
        if source_op is None:
            return self.max_rework_visits
        if source_op == "ndt" and source_op not in self._rework_caps:
            return max((cap for source, cap in self._rework_caps.items() if source.endswith("__ndt")), default=0)
        return self._rework_caps.get(source_op, 0)

    def _record(self, metric: str, subline: str | None, time_s: float, **details: str | int | float | None) -> None:
        self._apply(_Milestone(metric, subline, time_s, tuple(details.items())))

    def _apply(self, milestone: _Milestone) -> None:
        metric, subline = milestone.metric, milestone.subline
        targets = SUBLINES if subline is None else (subline,)
        counts = tuple(self._counts[target] for target in targets)
        for counter in counts:
            counter[metric] += 1
        details = dict(milestone.details)
        if metric == "asrs_transfers":
            if subline != ASRS_WAREHOUSE:
                self._counts[ASRS_WAREHOUSE][metric] += 1
            category = details["category"]
            if category is not None:
                self._asrs_counts[category] += 1
        elif metric == "ops_completed":
            op_id = details["op_id"]
            self._g4_ops[subline][op_id] = None
            if op_id in self._rework_caps or op_id == "ndt" or op_id.endswith("__ndt"):
                self._ndt_sources[details["component_id"]] = (subline, op_id)
        elif metric == "rework_events":
            self._rework_visits[details["component_id"]] += 1
        self._milestones.append(milestone)

    def record_wagon_disassembly(self, wagon_id: str, time_s: float) -> None:
        self._record("disassembled", None, time_s, wagon_id=wagon_id)

    def record_outbound_transfer(self, subline: str, component_id: str, time_s: float, agv: bool = True) -> None:
        if agv:
            self._record("outbound_agv", subline, time_s, component_id=component_id)

    def record_subline_operation(self, subline: str, component_id: str, op_id: str, time_s: float) -> None:
        self._record("ops_completed", subline, time_s, component_id=component_id, op_id=op_id)

    def record_operation_interval(
        self,
        subline: str,
        component_id: str,
        op_id: str,
        start_s: float,
        end_s: float,
        *,
        station_id: str | None = None,
    ) -> None:
        """Record an independently scheduled operation span (start_s -> end_s)."""
        self._record("ops_completed", subline, float(end_s), component_id=component_id, op_id=op_id)
        self._operation_intervals.append({
            "subline": subline,
            "component_id": component_id,
            "op_id": op_id,
            "start_s": float(start_s),
            "end_s": float(end_s),
            "station_id": station_id,
        })

    def register_expected_transfer(
        self,
        expected_key: str,
        subline: str,
        phase: str,
        component_id: str,
        time_s: float,
        *,
        wagon_id: str | None = None,
        category: str = "cross_line",
    ) -> None:
        """Independently register an expected transport leg derived from static BOM/routing."""
        self._expected_bom_transfers[str(expected_key)] = {
            "expected_key": str(expected_key),
            "subline": subline,
            "phase": phase,
            "component_id": component_id,
            "wagon_id": (None if wagon_id is None else str(wagon_id)),
            "category": category,
            "registered_s": float(time_s),
        }

    def register_expected_wagon_bom(
        self,
        wagon_id: str,
        process_topology_mode: str,
        time_s: float,
        *,
        include_asrs_batch: bool = False,
        asrs_subline: str = "bogie",
    ) -> None:
        """Independently derive all mandatory cross-line (and batch ASRS) legs from wagon BOM."""
        wid = str(wagon_id)
        prefix_map = {"bogie": "BG", "wheelset": "WS", "coupler": "CP", "brake_valve": "BV"}
        for subline, px in prefix_map.items():
            cid = f"{px}-{wid}"
            for phase in ("outbound", "return"):
                self.register_expected_transfer(
                    f"bom:{wid}:{subline}:{phase}",
                    subline,
                    phase,
                    cid,
                    time_s,
                    wagon_id=wid,
                    category="cross_line",
                )
        if include_asrs_batch:
            self.register_expected_transfer(
                f"bom:{wid}:asrs_consumable",
                asrs_subline,
                "asrs_consumable",
                "consumable_pallet",
                time_s,
                wagon_id=wid,
                category="asrs_physical",
            )
            self.register_expected_transfer(
                f"bom:{wid}:asrs_fixture_return",
                asrs_subline,
                "asrs_fixture_return",
                "consumable_pallet",
                time_s,
                wagon_id=wid,
                category="asrs_physical",
            )

    def register_required_transfer(
        self,
        transfer_id: str,
        subline: str,
        phase: str,
        component_id: str,
        time_s: float,
        *,
        wagon_id: str | None = None,
        category: str = "cross_line",
        expected_key: str | None = None,
    ) -> None:
        """Register an independent required transport leg in the demand denominator."""
        self._required_transfers[str(transfer_id)] = {
            "transfer_id": str(transfer_id),
            "subline": subline,
            "phase": phase,
            "component_id": component_id,
            "wagon_id": (None if wagon_id is None else str(wagon_id)),
            "category": category,
            "released_s": float(time_s),
            "expected_key": expected_key,
        }

    def record_verified_delivery(
        self,
        transfer_id: str,
        subline: str,
        phase: str,
        component_id: str,
        receipt_id: str,
        carrier_id: str,
        time_s: float,
        *,
        category: str = "cross_line",
        expected_key: str | None = None,
    ) -> None:
        """Record a custody DELIVERY_RECEIPT-verified AGV delivery for coverage accounting."""
        key = str(transfer_id)
        self._verified_deliveries[key] = {
            "transfer_id": key,
            "subline": subline,
            "phase": phase,
            "component_id": component_id,
            "receipt_id": str(receipt_id),
            "carrier_id": str(carrier_id),
            "category": category,
            "delivered_s": float(time_s),
            "expected_key": expected_key,
        }

    def record_ndt_rework(
        self, component_id: str, time_s: float, condition: str = NDT_REWORK_CONDITION,
    ) -> bool:
        subline, source = self._ndt_sources.get(component_id, ("wheelset", None))
        if condition != NDT_REWORK_CONDITION or self._rework_visits[component_id] >= self.rework_cap(source):
            return False
        self._record("rework_events", subline, time_s, component_id=component_id, condition=condition)
        return True

    def record_return_transfer(self, subline: str, component_id: str, time_s: float, agv: bool = True) -> None:
        if agv:
            self._record("return_agv", subline, time_s, component_id=component_id)

    def record_wagon_assembly(self, wagon_id: str, time_s: float) -> None:
        self._completed_wagons.add(str(wagon_id))
        self._record("assembled", None, time_s, wagon_id=wagon_id)

    def record_asrs_transfer(
        self, kind: str, sku: str, qty: int | float, time_s: float,
        subline: str = ASRS_WAREHOUSE, fixture_sku: str | None = None,
    ) -> None:
        if qty <= 0:
            return
        self._record("asrs_transfers", subline, time_s, kind=kind, sku=sku, qty=qty,
                     fixture_sku=fixture_sku, category=_asrs_metric(kind, sku, fixture_sku))

    def record_serial_hold(self, subline: str, component_id: str, reason: str, time_s: float) -> None:
        self._record("serial_holds", subline, time_s, component_id=component_id, reason=reason)

    def record_pool_substitution(self, subline: str, component_id: str, replacement_id: str, time_s: float) -> None:
        self._record("pool_substitutions", subline, time_s, component_id=component_id, replacement_id=replacement_id)

    @staticmethod
    def _bom_event_time(time_s: float) -> float:
        if isinstance(time_s, bool) or not isinstance(time_s, (int, float)):
            raise ValueError("time_s must be finite and nonnegative")
        value = float(time_s)
        if not isfinite(value) or value < 0:
            raise ValueError("time_s must be finite and nonnegative")
        return value

    def register_expected_bom_legs(
        self,
        wagon_id: int,
        legs: Sequence[Any],
        *,
        batching_contract: str = "single_part",
        evidence_tier: str = "F1_parametric_9part",
    ) -> int:
        """Pre-register independent physical demand before any dispatch occurs."""
        if type(wagon_id) is not int or wagon_id < 0:
            raise ValueError("wagon_id must be a nonnegative integer")
        if wagon_id in self._expected_bom_wagons:
            raise ValueError(f"Wagon {wagon_id} already has registered BOM legs")
        if batching_contract not in {"single_part", "legal_carrier_batched"}:
            raise ValueError("Unknown batching_contract")
        if not isinstance(evidence_tier, str) or not evidence_tier.strip():
            raise ValueError("evidence_tier must be nonempty")
        if isinstance(legs, (str, bytes)) or not isinstance(legs, Sequence):
            raise ValueError("legs must be a sequence of ExpectedLegSpec entries")
        entries: list[tuple[str, dict[str, Any]]] = []
        seen: set[str] = set()
        for leg in legs:
            key = getattr(leg, "leg_key", None)
            if not isinstance(key, str) or not key or key in seen or key in self._expected_bom_legs:
                raise ValueError(f"Duplicate or invalid expected BOM leg_key {key!r}")
            if getattr(leg, "wagon_id", wagon_id) != wagon_id:
                raise ValueError("Expected BOM leg belongs to a different wagon")
            seen.add(key)
            entries.append((key, {
                "leg_key": key,
                "wagon_id": wagon_id,
                "kind": getattr(leg, "kind", None),
                "phase": getattr(leg, "phase", None),
                "part_ids": tuple(getattr(leg, "part_ids", ())),
                "parent_id": getattr(leg, "parent_id", None),
                "payload_units": getattr(leg, "payload_units", None),
                "batching_contract": batching_contract,
                "evidence_tier": evidence_tier,
            }))
        self._expected_bom_wagons[wagon_id] = {
            "batching_contract": batching_contract,
            "evidence_tier": evidence_tier,
        }
        for key, row in entries:
            self._expected_bom_legs[key] = row
        return len(entries)

    def record_bom_leg_released(self, leg_key: str, *, job_id: str | int, time_s: float) -> None:
        """Reconcile a real job release without changing the expected denominator."""
        if leg_key not in self._expected_bom_legs:
            raise ValueError(f"Unknown expected BOM leg_key {leg_key!r}")
        if leg_key in self._released_bom_legs:
            raise ValueError(f"Expected BOM leg {leg_key!r} is already released")
        if not isinstance(job_id, (str, int)) or isinstance(job_id, bool) or not str(job_id):
            raise ValueError("job_id must be a string or integer")
        self._released_bom_legs[leg_key] = {
            "job_id": job_id,
            "time_s": self._bom_event_time(time_s),
        }

    def record_bom_leg_delivered(
        self,
        leg_key: str,
        *,
        job_id: str | int,
        carrier_id: str | int,
        time_s: float,
        part_ids: Sequence[str] = (),
    ) -> None:
        """Attach verified physical delivery evidence to a pre-registered leg."""
        if leg_key not in self._expected_bom_legs:
            raise ValueError(f"Unknown expected BOM leg_key {leg_key!r}")
        if leg_key in self._delivered_bom_legs:
            raise ValueError(f"Expected BOM leg {leg_key!r} is already delivered")
        if not isinstance(job_id, (str, int)) or isinstance(job_id, bool) or not str(job_id):
            raise ValueError("job_id must be a string or integer")
        if not isinstance(carrier_id, (str, int)) or isinstance(carrier_id, bool) or not str(carrier_id):
            raise ValueError("carrier_id must be a string or integer")
        if isinstance(part_ids, (str, bytes)) or not isinstance(part_ids, Sequence):
            raise ValueError("part_ids must be a sequence")
        timestamp = self._bom_event_time(time_s)
        self._delivered_bom_legs[leg_key] = {
            "job_id": job_id,
            "carrier_id": carrier_id,
            "time_s": timestamp,
            "part_ids": tuple(part_ids) or self._expected_bom_legs[leg_key]["part_ids"],
        }

    def snapshot(self) -> SublineSnapshot:
        return SublineSnapshot(
            self.kitting_mode,
            tuple(self._milestones),
            tuple((k, dict(v)) for k, v in self._required_transfers.items()),
            tuple((k, dict(v)) for k, v in self._verified_deliveries.items()),
            tuple(sorted(self._completed_wagons)),
            tuple(dict(row) for row in self._operation_intervals),
            tuple((k, dict(v)) for k, v in self._expected_bom_transfers.items()),
            self.max_rework_visits,
            tuple(self._rework_caps.items()),
            tuple((k, dict(v)) for k, v in self._expected_bom_legs.items()),
            tuple((k, dict(v)) for k, v in self._released_bom_legs.items()),
            tuple((k, dict(v)) for k, v in self._delivered_bom_legs.items()),
            tuple((k, dict(v)) for k, v in self._expected_bom_wagons.items()),
        )

    def restore(self, snap: SublineSnapshot) -> None:
        self.kitting_mode = snap.kitting_mode
        self.max_rework_visits = snap.max_rework_visits
        if snap.rework_caps:
            self._rework_caps = dict(snap.rework_caps)
        self._reset_activity()
        for milestone in snap.milestones:
            self._apply(milestone)
        self._required_transfers = {k: dict(v) for k, v in snap.required_transfers}
        self._verified_deliveries = {k: dict(v) for k, v in snap.verified_deliveries}
        self._completed_wagons = set(snap.completed_wagons)
        self._operation_intervals = [dict(row) for row in snap.operation_intervals]
        self._expected_bom_transfers = {k: dict(v) for k, v in snap.expected_bom_transfers}
        self._expected_bom_legs = {k: dict(v) for k, v in snap.expected_bom_legs}
        self._released_bom_legs = {k: dict(v) for k, v in snap.released_bom_legs}
        self._delivered_bom_legs = {k: dict(v) for k, v in snap.delivered_bom_legs}
        self._expected_bom_wagons = {k: dict(v) for k, v in snap.expected_bom_wagons}

    def _physical_bom_reconciliation(self) -> dict[str, Any]:
        expected = len(self._expected_bom_legs)
        released = len(self._released_bom_legs)
        verified = len(self._delivered_bom_legs)
        metadata = next(iter(self._expected_bom_wagons.values()), {})
        return {
            "bom_granularity": "per_instance_9part",
            "evidence_tier": metadata.get("evidence_tier", "F1_parametric_9part"),
            "batching_contract": metadata.get("batching_contract", "single_part"),
            "expected_legs_count": expected,
            "released_legs_count": released,
            "verified_agv_legs_count": verified,
            "missing_unreleased_legs_count": expected - released,
            "outstanding_legs_count": expected - verified,
            "agv_required_coverage_pct": 100.0 * verified / expected if expected else 0.0,
        }

    def to_dict(self) -> dict[str, Any]:
        sublines = {}
        for subline, counts in self._counts.items():
            status = "active" if counts else "idle"
            if counts["assembled"] and counts["assembled"] >= counts["disassembled"]:
                status = "complete"
            sublines[subline] = {
                **{metric: counts[metric] for metric in _SUBLINE_METRICS},
                "status": status,
                "g4_operations": tuple(self._g4_ops[subline]),
            }
        agv = sum(self._counts[subline]["outbound_agv"] + self._counts[subline]["return_agv"] for subline in SUBLINES)
        manual = 0
        total = agv + manual

        req_cross = [r for r in self._required_transfers.values() if r["category"] == "cross_line"]
        ver_cross = sum(1 for r in req_cross if r["transfer_id"] in self._verified_deliveries)
        req_comp = [r for r in req_cross if r["wagon_id"] is not None and r["wagon_id"] in self._completed_wagons]
        ver_comp = sum(1 for r in req_comp if r["transfer_id"] in self._verified_deliveries)
        unverified_cross = [r for r in req_cross if r["transfer_id"] not in self._verified_deliveries]
        missing_on_completed = sum(
            1 for r in unverified_cross if r["wagon_id"] is not None and r["wagon_id"] in self._completed_wagons
        )
        in_transit_at_cutoff = len(unverified_cross) - missing_on_completed

        req_asrs = [r for r in self._required_transfers.values() if r["category"] == "asrs_physical"]
        ver_asrs = sum(1 for r in req_asrs if r["transfer_id"] in self._verified_deliveries)

        released_expected_keys = {
            r.get("expected_key") or f"bom:{r['wagon_id']}:{r['subline']}:{r['phase']}"
            for r in req_cross
            if r.get("wagon_id") is not None
        }
        released_asrs_keys = {
            r.get("expected_key")
            for r in req_asrs
            if r.get("expected_key") is not None
        }
        # Map verified deliveries back to released required expected_key when explicit key absent
        req_to_exp = {
            r["transfer_id"]: (r.get("expected_key") or (f"bom:{r['wagon_id']}:{r['subline']}:{r['phase']}" if r.get("wagon_id") else None))
            for r in self._required_transfers.values()
        }
        verified_exp_cross = {
            (self._verified_deliveries[tid].get("expected_key") or req_to_exp.get(tid))
            for tid in self._verified_deliveries
        }
        exp_cross = [e for e in self._expected_bom_transfers.values() if e["category"] == "cross_line"]
        exp_asrs = [e for e in self._expected_bom_transfers.values() if e["category"] == "asrs_physical"]
        unreleased_exp_cross = sum(1 for e in exp_cross if e["expected_key"] not in released_expected_keys)
        unreleased_exp_asrs = sum(1 for e in exp_asrs if e["expected_key"] not in released_asrs_keys)
        exp_comp_bom = [e for e in exp_cross if e["wagon_id"] is not None and e["wagon_id"] in self._completed_wagons]
        ver_comp_bom = sum(1 for e in exp_comp_bom if e["expected_key"] in verified_exp_cross)

        return {
            "covered_sublines": self.covered_sublines,
            "cross_line_agv_transfers": agv,
            "cross_line_manual_transfers": manual,
            "cross_line_agv_ratio": agv / total if total else 1.0,
            "required_cross_line_transfers": len(req_cross),
            "verified_agv_deliveries": ver_cross,
            "cross_line_coverage_ratio": (ver_cross / len(req_cross)) if req_cross else None,
            "required_completed_cohort_transfers": len(req_comp),
            "verified_completed_cohort_deliveries": ver_comp,
            "completed_wagon_coverage_ratio": (ver_comp / len(req_comp)) if req_comp else None,
            "unverified_cross_line_transfers": len(unverified_cross),
            "in_transit_cross_line_at_cutoff": in_transit_at_cutoff,
            "missing_deliveries_on_completed_wagons": missing_on_completed,
            "expected_bom_cross_line_transfers": len(exp_cross),
            "unreleased_expected_cross_line_transfers": unreleased_exp_cross,
            "completed_wagon_expected_bom_transfers": len(exp_comp_bom),
            "completed_wagon_verified_bom_deliveries": ver_comp_bom,
            "completed_wagon_bom_coverage_ratio": (ver_comp_bom / len(exp_comp_bom)) if exp_comp_bom else None,
            "expected_bom_asrs_transfers": len(exp_asrs),
            "unreleased_expected_asrs_transfers": unreleased_exp_asrs,
            "required_asrs_physical_transfers": len(req_asrs),
            "verified_asrs_physical_deliveries": ver_asrs,
            "asrs_physical_coverage_ratio": (ver_asrs / len(req_asrs)) if req_asrs else None,
            "operation_interval_count": len(self._operation_intervals),
            "asrs_transactions": self._counts[ASRS_WAREHOUSE]["asrs_transfers"],
            "consumable_transfers": self._asrs_counts["consumable_transfers"],
            "empty_fixture_returns": self._asrs_counts["empty_fixture_returns"],
            "finished_goods_putaways": self._asrs_counts["finished_goods_putaways"],
            "rework_events": sum(self._rework_visits.values()),
            "max_rework_visits_observed": max(self._rework_visits.values(), default=0),
            "rework_cap": self.rework_cap(),
            "kitting_mode": self.kitting_mode,
            "serial_matched_sublines": self.serial_matched_sublines,
            "pooled_sublines": self.pooled_sublines,
            "serial_hold_events": sum(self._counts[subline]["serial_holds"] for subline in SUBLINES),
            "pool_substitutions": sum(self._counts[subline]["pool_substitutions"] for subline in SUBLINES),
            "g4_station_count": len(self._stations),
            "g4_operation_count": len(self._operations),
            "g5_item_count": len(self._items),
            **({"physical_bom_reconciliation": self._physical_bom_reconciliation()}
               if self._expected_bom_legs else {}),
            "sublines": sublines,
        }
