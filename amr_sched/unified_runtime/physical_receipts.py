"""Independent reconciliation of observed nine-part transport and custody receipts.

Engine milestones prove that a job milestone was emitted.  They do not directly
encode physical cargo identity; this module therefore cross-checks the actual
job binding, BOM-derived routing, and the custody ledger without treating the
expected number of completed wagons as delivery evidence.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from math import isfinite
from typing import Any

from .physical_bom import (
    BatchingContract,
    ExpectedDemandLedger,
    ExpectedLegSpec,
    expected_legs_for_wagon,
    generate_wagon_bom_9part,
)

_MILESTONES = frozenset({"picked", "delivered"})
_TRANSPORT_EVENTS = frozenset({"dispatched", "delivered"})
_CUSTODY_EVENTS = frozenset({
    "disassembled", "dispatched", "delivered", "serviced", "core_serviced",
    "bogie_reassembled", "joined_parent", "wagon_reassembled",
})


def _finite_time(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = float(value)
    return result if isfinite(result) and result >= 0.0 else None


def _integer(value: Any) -> int | None:
    return value if type(value) is int and value >= 0 else None


def reconcile_physical_receipts(
    *,
    wagon_ids: Iterable[int],
    completed_wagon_ids: Iterable[int],
    contract: BatchingContract,
    facilities_by_wagon: Mapping[int, Mapping[str, str]],
    jobs: Sequence[Any],
    job_legs: Mapping[int, ExpectedLegSpec],
    event_log: Sequence[Sequence[Any]],
    ledger: ExpectedDemandLedger,
    observation_cutoff_s: float,
) -> dict[str, Any]:
    """Return deterministic, JSON-safe transport evidence and discrepancies.

    Expected legs are regenerated from the BOM and routing contract.  An open
    wagon may have an unreleased, queued, or in-transit suffix.  Any malformed
    or contradictory observed prefix is invalid, including on an open wagon.
    """
    if not isinstance(contract, BatchingContract):
        raise ValueError("contract must be a BatchingContract")
    cutoff = _finite_time(observation_cutoff_s)
    if cutoff is None:
        raise ValueError("observation_cutoff_s must be finite and nonnegative")
    wagons = tuple(sorted(set(wagon_ids)))
    completed = frozenset(completed_wagon_ids)
    if any(type(wagon_id) is not int or wagon_id < 0 for wagon_id in wagons):
        raise ValueError("wagon_ids must be nonnegative integers")
    if not completed.issubset(wagons):
        raise ValueError("completed_wagon_ids must be inducted wagon IDs")

    expected: dict[str, ExpectedLegSpec] = {}
    parts_by_wagon: dict[int, dict[str, Any]] = {}
    for wagon_id in wagons:
        parts_by_wagon[wagon_id] = {
            part.instance_id: part for part in generate_wagon_bom_9part(wagon_id)
        }
        for leg in expected_legs_for_wagon(wagon_id, contract):
            expected[leg.leg_key] = leg

    parts_by_id = {
        part_id: part
        for wagon_parts in parts_by_wagon.values()
        for part_id, part in wagon_parts.items()
    }

    snapshot = ledger.snapshot()
    releases = {row.leg_key: row for row in snapshot.releases}
    demand_deliveries = {row.leg_key: row for row in snapshot.deliveries}
    custody = ledger.ownership.receipts
    discrepancies: list[dict[str, Any]] = []
    invalid_legs: set[str] = set()
    orphan_event_count = 0
    malformed_event_count = 0

    def reject(
        code: str,
        detail: str,
        *,
        leg_key: str | None = None,
        job_id: int | None = None,
        wagon_id: int | None = None,
    ) -> None:
        if leg_key is not None:
            invalid_legs.add(leg_key)
            if wagon_id is None and leg_key in expected:
                wagon_id = expected[leg_key].wagon_id
        discrepancies.append({
            "code": code,
            "leg_key": leg_key,
            "job_id": job_id,
            "wagon_id": wagon_id,
            "detail": detail,
        })

    jobs_by_id: dict[int, Any] = {}
    for job in jobs:
        job_id = _integer(getattr(job, "id", None))
        if job_id is None:
            reject("malformed_engine_job", "Engine job has no nonnegative integer ID")
            continue
        if job_id in jobs_by_id:
            reject("duplicate_engine_job", "Engine job ID occurs more than once", job_id=job_id)
            continue
        jobs_by_id[job_id] = job

    binding_by_leg: dict[str, list[tuple[int, ExpectedLegSpec]]] = defaultdict(list)
    binding_job_counts: Counter[int] = Counter()
    for raw_job_id, leg in sorted(job_legs.items(), key=lambda row: (str(row[0]), str(row[1]))):
        job_id = _integer(raw_job_id)
        if job_id is None or not isinstance(leg, ExpectedLegSpec):
            reject("malformed_job_binding", "Job-to-leg binding has an invalid job ID or leg")
            continue
        binding_by_leg[leg.leg_key].append((job_id, leg))
        binding_job_counts[job_id] += 1

    for job_id in sorted(set(jobs_by_id) - set(binding_job_counts)):
        reject("orphan_engine_job", "Engine job has no actual job-to-leg binding", job_id=job_id)
    for job_id, count in sorted(binding_job_counts.items()):
        if count > 1:
            reject(
                "duplicate_engine_job_binding",
                "Engine job ID is bound more than once",
                job_id=job_id,
            )

    events_by_job: dict[int, list[dict[str, Any]]] = defaultdict(list)
    milestone_counts: Counter[str] = Counter()
    previous_time: float | None = None
    for sequence, row in enumerate(event_log):
        if (
            not isinstance(row, (tuple, list)) or len(row) < 2
            or not isinstance(row[1], str) or row[1] not in _MILESTONES
        ):
            continue
        milestone = str(row[1])
        milestone_counts[milestone] += 1
        if len(row) != 4:
            malformed_event_count += 1
            orphan_event_count += 1
            reject("malformed_engine_event", f"{milestone} event must be (time, kind, job, agent)")
            continue
        time_s = _finite_time(row[0])
        job_id = _integer(row[2])
        agent_id = _integer(row[3])
        if time_s is None or job_id is None or agent_id is None:
            malformed_event_count += 1
            orphan_event_count += 1
            reject(
                "malformed_engine_event",
                f"{milestone} event has a non-finite/negative time or invalid job/agent ID",
                job_id=job_id,
            )
            continue
        if previous_time is not None and time_s < previous_time:
            reject(
                "engine_event_time_regression",
                "Production milestones are not ordered by nondecreasing observation time",
                job_id=job_id,
            )
        previous_time = time_s
        if time_s > cutoff:
            reject(
                "event_after_observation_cutoff",
                f"Observed event time {time_s} exceeds cutoff {cutoff}",
                job_id=job_id,
            )
        if job_id not in job_legs or job_id not in jobs_by_id:
            orphan_event_count += 1
            reject(
                "orphan_executed_movement",
                f"Executed {milestone} milestone has no actual job-to-leg binding",
                job_id=job_id,
            )
            continue
        events_by_job[job_id].append({
            "sequence": sequence,
            "time_s": time_s,
            "job_id": job_id,
            "agent_id": agent_id,
            "milestone": milestone,
        })

    custody_by_key: dict[tuple[str, str, str], list[Any]] = defaultdict(list)
    custody_by_part_event: dict[tuple[str, str], list[Any]] = defaultdict(list)
    custody_states: dict[str, str] = {}
    custody_last_time: dict[str, float] = {}
    dispatch_identity: dict[str, tuple[str, str]] = {}
    seen_custody: set[tuple[str, str, str | None]] = set()
    previous_custody_time: float | None = None
    nested = contract.process_topology_mode == "nested_blocks"
    for receipt in custody:
        time_s = _finite_time(getattr(receipt, "time_s", None))
        event_kind = getattr(receipt, "event_kind", None)
        part_id = getattr(receipt, "part_id", None)
        holder_id = getattr(receipt, "holder_id", None)
        carrier_id = getattr(receipt, "carrier_id", None)
        leg_key = getattr(receipt, "leg_key", None)
        if not isinstance(part_id, str) or part_id not in parts_by_id:
            reject(
                "orphan_custody_receipt",
                f"Custody part {part_id!r} is absent from the regenerated BOM",
                leg_key=leg_key if isinstance(leg_key, str) else None,
            )
            continue
        if (
            not isinstance(event_kind, str) or event_kind not in _CUSTODY_EVENTS or time_s is None
            or not isinstance(holder_id, str) or not holder_id
        ):
            reject(
                "malformed_custody_receipt",
                "Custody receipt has an illegal event, timestamp, part, or holder schema",
                leg_key=leg_key if isinstance(leg_key, str) else None,
            )
            continue
        if previous_custody_time is not None and time_s < previous_custody_time:
            reject(
                "custody_time_regression",
                "Custody receipts are not ordered by nondecreasing observation time",
                leg_key=leg_key if isinstance(leg_key, str) else None,
            )
        previous_custody_time = time_s
        if time_s > cutoff:
            reject(
                "custody_after_observation_cutoff",
                f"Custody event time {time_s} exceeds cutoff {cutoff}",
                leg_key=leg_key if isinstance(leg_key, str) else None,
            )
        if part_id in custody_last_time and time_s < custody_last_time[part_id]:
            reject(
                "custody_part_time_regression",
                "Part custody time moved backwards",
                leg_key=leg_key if isinstance(leg_key, str) else None,
            )
            continue
        custody_last_time[part_id] = time_s
        if event_kind in _TRANSPORT_EVENTS:
            if (
                not isinstance(carrier_id, str) or not carrier_id
                or not isinstance(leg_key, str) or not leg_key
            ):
                reject(
                    "malformed_custody_receipt",
                    "Transport custody requires nonempty carrier and leg identities",
                    leg_key=leg_key if isinstance(leg_key, str) else None,
                )
                continue
        elif carrier_id is not None or leg_key is not None:
            reject(
                "malformed_custody_receipt",
                "Process custody cannot carry transport carrier or leg identities",
            )
            continue
        identity = (part_id, event_kind, leg_key)
        if identity in seen_custody:
            code = {
                "dispatched": "duplicate_dispatch_receipt",
                "delivered": "duplicate_delivery_receipt",
            }.get(event_kind, "duplicate_custody_receipt")
            reject(
                code,
                f"Duplicate {event_kind} custody receipt for one part and leg",
                leg_key=leg_key,
            )
            continue
        seen_custody.add(identity)

        leg = None
        if event_kind in _TRANSPORT_EVENTS:
            if leg_key not in expected:
                reject(
                    "orphan_custody_receipt",
                    f"{event_kind} custody receipt refers to an unknown expected leg",
                    leg_key=leg_key,
                )
                continue
            leg = expected[leg_key]
            if part_id not in leg.part_ids:
                reject(
                    "custody_cargo_identity_mismatch",
                    f"Custody part {part_id!r} is not cargo for the bound expected leg",
                    leg_key=leg_key,
                )
                continue

        part = parts_by_id[part_id]
        state = custody_states.get(part_id, "ON_WAGON")
        next_state: str | None = None
        required_holder = holder_id
        if event_kind == "disassembled":
            if state == "ON_WAGON":
                next_state = "DISASSEMBLED"
            required_holder = part.parent_id if part.kind == "wheelset" else "disassembly"
        elif event_kind == "dispatched":
            outbound = leg.phase in {"outbound", "nested_outbound"}
            required_state = "DISASSEMBLED" if outbound else "SERVICED"
            if state == required_state:
                next_state = "IN_TRANSIT_OUT" if outbound else "IN_TRANSIT_BACK"
            required_holder = carrier_id
        elif event_kind == "delivered":
            outbound = leg.phase in {"outbound", "nested_outbound"}
            required_state = "IN_TRANSIT_OUT" if outbound else "IN_TRANSIT_BACK"
            if state == required_state:
                next_state = "AT_SUBLINE" if outbound else "AT_JOIN"
            required_holder = (
                part.parent_id if leg.phase == "nested_return"
                else "assembly" if leg.phase == "return"
                else part.kind
            )
        elif event_kind == "serviced":
            if state == "AT_SUBLINE" and not (nested and part.kind == "bogie"):
                next_state = "SERVICED"
            required_holder = part.kind
        elif event_kind == "core_serviced":
            if state == "AT_SUBLINE" and nested and part.kind == "bogie":
                next_state = "CORE_SERVICED"
            required_holder = part.kind
        elif event_kind == "bogie_reassembled":
            if state == "CORE_SERVICED" and nested and part.kind == "bogie":
                next_state = "SERVICED"
            required_holder = part.kind
        elif event_kind == "joined_parent":
            if state == "AT_JOIN" and nested and part.kind == "wheelset":
                next_state = "JOINED_PARENT"
            required_holder = part.parent_id
        elif event_kind == "wagon_reassembled":
            required_state = "JOINED_PARENT" if nested and part.kind == "wheelset" else "AT_JOIN"
            if state == required_state:
                next_state = "REASSEMBLED"
            required_holder = f"W{part.wagon_id:05d}"
        if next_state is None:
            reject(
                "custody_event_precedence",
                f"{event_kind} is illegal after custody state {state}",
                leg_key=leg_key,
            )
            continue
        if holder_id != required_holder:
            code = "dispatch_holder_mismatch" if event_kind == "dispatched" else "custody_holder_mismatch"
            reject(
                code,
                f"Custody holder {holder_id!r} differs from required {required_holder!r}",
                leg_key=leg_key,
            )
            continue
        if event_kind == "delivered" and dispatch_identity.get(part_id) != (carrier_id, leg_key):
            reject(
                "delivery_receipt_mismatch",
                "Delivery carrier/leg differs from the preceding part dispatch",
                leg_key=leg_key,
            )
            continue

        custody_states[part_id] = next_state
        if event_kind == "dispatched":
            dispatch_identity[part_id] = (carrier_id, leg_key)
        custody_by_part_event[part_id, event_kind].append(receipt)
        if event_kind in _TRANSPORT_EVENTS:
            custody_by_key[leg_key, event_kind, part_id].append(receipt)

    for leg_key in sorted(set(releases) - set(expected)):
        reject("orphan_release_receipt", "Demand release refers to an unknown expected leg", leg_key=leg_key)
    for leg_key in sorted(set(demand_deliveries) - set(expected)):
        reject("orphan_delivery_receipt", "Demand delivery refers to an unknown expected leg", leg_key=leg_key)

    per_wagon: dict[str, dict[str, Any]] = {}
    verified_by_leg: set[str] = set()
    status_by_leg: dict[str, str] = {}
    for wagon_id in wagons:
        wagon_legs = sorted(
            (leg for leg in expected.values() if leg.wagon_id == wagon_id),
            key=lambda leg: leg.leg_key,
        )
        counts: Counter[str] = Counter()
        leg_rows: dict[str, dict[str, Any]] = {}
        for leg in wagon_legs:
            key = leg.leg_key
            release = releases.get(key)
            bindings = binding_by_leg.get(key, [])
            binding_job_id: int | None = None
            job = None
            before_errors = len(discrepancies)
            if release is None and bindings:
                reject("unreleased_job_binding", "A job is bound before its demand release", leg_key=key)
            if release is not None and not bindings:
                reject("missing_job_binding", "Released demand has no actual engine job binding", leg_key=key)
            if len(bindings) > 1:
                reject("duplicate_job_binding", "More than one engine job is bound to the expected leg", leg_key=key)
            if bindings:
                binding_job_id, bound_leg = bindings[0]
                job = jobs_by_id.get(binding_job_id)
                if bound_leg != leg:
                    reject(
                        "expected_identity_mismatch",
                        "Actual binding differs from independently regenerated BOM/routing identity",
                        leg_key=key,
                        job_id=binding_job_id,
                    )
                if release is not None and release.job_id != str(binding_job_id):
                    reject(
                        "release_job_identity_mismatch",
                        "Demand release job ID differs from the actual binding",
                        leg_key=key,
                        job_id=binding_job_id,
                    )
                if job is None:
                    reject(
                        "missing_engine_job",
                        "Bound job is absent from the engine job table",
                        leg_key=key,
                        job_id=binding_job_id,
                    )
                else:
                    if getattr(job, "leg_key", None) != key:
                        reject(
                            "job_leg_key_mismatch",
                            "Engine transport leg_key differs from its actual binding",
                            leg_key=key,
                            job_id=binding_job_id,
                        )
                    if getattr(job, "component", None) != leg.kind or getattr(job, "phase", None) != leg.phase:
                        reject(
                            "job_routing_identity_mismatch",
                            "Engine component/phase differs from BOM routing",
                            leg_key=key,
                            job_id=binding_job_id,
                        )
                    job_wagon = getattr(job, "wagon", None)
                    if job_wagon is not None and job_wagon != wagon_id:
                        reject(
                            "cross_wagon_job_binding",
                            "Engine transport wagon differs from cargo wagon",
                            leg_key=key,
                            job_id=binding_job_id,
                        )
                    if getattr(job, "payload_units", None) != leg.payload_units:
                        reject(
                            "job_payload_mismatch",
                            "Engine payload differs from independently derived cargo payload",
                            leg_key=key,
                            job_id=binding_job_id,
                        )
                    facilities = facilities_by_wagon.get(wagon_id, {})
                    if leg.phase == "outbound":
                        origin_stage, destination_stage = "disassembly", leg.kind
                    elif leg.phase == "nested_outbound":
                        origin_stage, destination_stage = "bogie", "wheelset"
                    elif leg.phase == "nested_return":
                        origin_stage, destination_stage = "wheelset", "bogie"
                    else:
                        origin_stage, destination_stage = leg.kind, "assembly"
                    expected_origin = facilities.get(origin_stage)
                    expected_destination = facilities.get(destination_stage)
                    if (
                        expected_origin is None
                        or expected_destination is None
                        or getattr(job, "origin", None) != expected_origin
                        or getattr(job, "destination", None) != expected_destination
                    ):
                        reject(
                            "job_endpoint_mismatch",
                            "Engine endpoints differ from the wagon's committed physical routing",
                            leg_key=key,
                            job_id=binding_job_id,
                        )
                    released_s = _finite_time(getattr(job, "released_s", None))
                    if release is not None and released_s != _finite_time(release.time_s):
                        reject(
                            "job_release_time_mismatch",
                            "Engine and demand-ledger release times differ",
                            leg_key=key,
                            job_id=binding_job_id,
                        )

            events = events_by_job.get(binding_job_id, []) if binding_job_id is not None else []
            picked = [event for event in events if event["milestone"] == "picked"]
            delivered = [event for event in events if event["milestone"] == "delivered"]
            if len(picked) > 1:
                reject("duplicate_pickup", "A job has more than one picked milestone", leg_key=key, job_id=binding_job_id)
            if len(delivered) > 1:
                reject("duplicate_delivery", "A job has more than one delivered milestone", leg_key=key, job_id=binding_job_id)
            if delivered and not picked:
                reject("delivery_without_pickup", "A delivered milestone has no preceding picked milestone", leg_key=key, job_id=binding_job_id)
            pickup = picked[0] if picked else None
            delivery = delivered[0] if delivered else None
            if pickup and delivery and (
                delivery["sequence"] < pickup["sequence"]
                or delivery["time_s"] < pickup["time_s"]
            ):
                reject("milestone_precedence", "Delivery precedes pickup in event order or time", leg_key=key, job_id=binding_job_id)
            if pickup and release is not None and pickup["time_s"] < _finite_time(release.time_s):
                reject("release_precedence", "Pickup precedes demand release", leg_key=key, job_id=binding_job_id)
            if release is None and events:
                reject("executed_unreleased_leg", "An unreleased expected leg has executed milestones", leg_key=key, job_id=binding_job_id)

            if job is not None:
                actual_agent = _integer(getattr(job, "agent", None))
                job_pickup = _finite_time(getattr(job, "picked_s", None))
                job_delivery = _finite_time(getattr(job, "delivered_s", None))
                if pickup is None and getattr(job, "picked_s", None) is not None:
                    reject("missing_pickup_event", "Job state records pickup but its event is missing", leg_key=key, job_id=binding_job_id)
                if delivery is None and getattr(job, "delivered_s", None) is not None:
                    reject("missing_delivery_event", "Job state records delivery but its event is missing", leg_key=key, job_id=binding_job_id)
                if pickup and (job_pickup is None or job_pickup != pickup["time_s"]):
                    reject("pickup_time_mismatch", "Job and event-log pickup times differ", leg_key=key, job_id=binding_job_id)
                if delivery and (job_delivery is None or job_delivery != delivery["time_s"]):
                    reject("delivery_time_mismatch", "Job and event-log delivery times differ", leg_key=key, job_id=binding_job_id)
                for event in events:
                    if actual_agent is None or event["agent_id"] != actual_agent:
                        reject("wrong_agent", "Milestone agent differs from the assigned engine job agent", leg_key=key, job_id=binding_job_id)
                if pickup and delivery and pickup["agent_id"] != delivery["agent_id"]:
                    reject("custody_agent_change", "Pickup and delivery agents differ within one job", leg_key=key, job_id=binding_job_id)

            for part_id in leg.part_ids:
                dispatches = custody_by_key.get((key, "dispatched", part_id), [])
                deliveries = custody_by_key.get((key, "delivered", part_id), [])
                if len(dispatches) > 1:
                    reject("duplicate_dispatch_receipt", "Part has duplicate dispatch custody receipts", leg_key=key, job_id=binding_job_id)
                if len(deliveries) > 1:
                    reject("duplicate_delivery_receipt", "Part has duplicate delivery custody receipts", leg_key=key, job_id=binding_job_id)
                dispatch = dispatches[0] if dispatches else None
                delivered_receipt = deliveries[0] if deliveries else None
                if pickup and dispatch is None:
                    reject("missing_dispatch_receipt", "Picked cargo has no custody dispatch receipt", leg_key=key, job_id=binding_job_id)
                if dispatch and not pickup:
                    reject("custody_without_pickup", "Custody dispatch has no engine picked milestone", leg_key=key, job_id=binding_job_id)
                if delivery and delivered_receipt is None:
                    reject("missing_delivery_custody", "Delivered cargo has no custody delivery receipt", leg_key=key, job_id=binding_job_id)
                if delivered_receipt and not delivery:
                    reject("custody_without_delivery", "Custody delivery has no engine delivered milestone", leg_key=key, job_id=binding_job_id)
                if pickup and dispatch:
                    if dispatch.time_s != pickup["time_s"] or dispatch.carrier_id != f"AGV:{pickup['agent_id']}":
                        reject("dispatch_receipt_mismatch", "Custody dispatch time/carrier differs from pickup", leg_key=key, job_id=binding_job_id)
                if delivery and delivered_receipt:
                    required_holder = (
                        leg.parent_id if leg.phase == "nested_return"
                        else "assembly" if leg.phase == "return"
                        else leg.kind
                    )
                    if (
                        delivered_receipt.time_s != delivery["time_s"]
                        or delivered_receipt.carrier_id != f"AGV:{delivery['agent_id']}"
                        or delivered_receipt.holder_id != required_holder
                    ):
                        reject("delivery_receipt_mismatch", "Custody delivery time/carrier/holder differs from routing", leg_key=key, job_id=binding_job_id)

                # Independent process/transport precedence from BOM routing and custody history.
                if pickup:
                    prerequisite_kind = (
                        "disassembled" if leg.phase in {"outbound", "nested_outbound"}
                        else "bogie_reassembled" if leg.kind == "bogie" and contract.process_topology_mode == "nested_blocks"
                        else "serviced"
                    )
                    prerequisites = [
                        row
                        for row in custody_by_part_event[part_id, prerequisite_kind]
                        if row.time_s <= pickup["time_s"]
                    ]
                    if not prerequisites:
                        reject("process_precedence", f"Pickup lacks prior {prerequisite_kind} custody evidence", leg_key=key, job_id=binding_job_id)
                    if leg.phase in {"return", "nested_return"}:
                        outbound_key = key.replace(":return", ":outbound").replace(":nested_return", ":nested_outbound")
                        outbound_receipts = custody_by_key.get((outbound_key, "delivered", part_id), [])
                        if not outbound_receipts or outbound_receipts[0].time_s > pickup["time_s"]:
                            reject("transport_precedence", "Return pickup lacks prior outbound delivery", leg_key=key, job_id=binding_job_id)
                    if leg.phase == "nested_outbound":
                        part = parts_by_wagon[wagon_id][part_id]
                        parent_arrivals = [
                            row
                            for row in custody_by_part_event[part.parent_id, "delivered"]
                            if row.time_s <= pickup["time_s"]
                        ]
                        if not parent_arrivals:
                            reject("parent_precedence", "Nested wheelset pickup precedes parent bogie arrival", leg_key=key, job_id=binding_job_id)

            demand = demand_deliveries.get(key)
            if delivery and demand is None:
                reject("missing_demand_delivery", "Observed delivery has no demand-ledger receipt", leg_key=key, job_id=binding_job_id)
            if demand and not delivery:
                reject("demand_without_observation", "Demand-ledger delivery has no observed engine delivery", leg_key=key, job_id=binding_job_id)
            if demand and delivery:
                if (
                    demand.job_id != str(binding_job_id)
                    or demand.carrier_id != f"AGV:{delivery['agent_id']}"
                    or demand.time_s != delivery["time_s"]
                    or demand.receipt_id != f"9part-receipt:{binding_job_id}"
                ):
                    reject("demand_receipt_mismatch", "Demand and engine/custody delivery identities differ", leg_key=key, job_id=binding_job_id)

            leg_invalid = len(discrepancies) != before_errors or key in invalid_legs
            if leg_invalid:
                status = "invalid"
            elif release is None:
                status = "unreleased"
            elif delivery:
                status = "verified"
                verified_by_leg.add(key)
            elif pickup:
                status = "in_transit"
            else:
                status = "released_unstarted"
            status_by_leg[key] = status
            counts[status] += 1
            leg_rows[key] = {
                "status": status,
                "job_id": binding_job_id,
                "part_ids": list(leg.part_ids),
                "parent_id": leg.parent_id,
                "picked_s": pickup["time_s"] if pickup else None,
                "delivered_s": delivery["time_s"] if delivery else None,
            }
        per_wagon[str(wagon_id)] = {
            "wagon_id": wagon_id,
            "completed": wagon_id in completed,
            "part_ids": sorted(parts_by_wagon[wagon_id]),
            "expected_legs_count": len(wagon_legs),
            "released_legs_count": sum(releases.get(leg.leg_key) is not None for leg in wagon_legs),
            "verified_agv_legs_count": counts["verified"],
            "unreleased_legs_count": counts["unreleased"],
            "released_unfinished_legs_count": counts["released_unstarted"] + counts["in_transit"],
            "released_unstarted_legs_count": counts["released_unstarted"],
            "in_transit_legs_count": counts["in_transit"],
            "invalid_legs_count": counts["invalid"],
            "legs": leg_rows,
        }
        if wagon_id in completed and counts["verified"] != len(wagon_legs):
            reject(
                "completed_wagon_receipt_deficit",
                "Completed wagon does not have a verified receipt for every BOM-derived leg",
                wagon_id=wagon_id,
            )

    # A bound engine job not represented in independent expected demand is an orphan,
    # even when its milestones have not yet executed.
    expected_binding_jobs = {
        bindings[0][0] for key, bindings in binding_by_leg.items() if key in expected and len(bindings) == 1
    }
    for job_id in sorted(set(job_legs) - expected_binding_jobs, key=str):
        if _integer(job_id) is not None:
            reject("orphan_job_binding", "Actual job binding is outside independent expected demand", job_id=job_id)

    verified = len(verified_by_leg)
    expected_count = len(expected)
    released_count = sum(status_by_leg[key] != "unreleased" for key in expected if key in releases)
    completed_verified = sum(
        row["verified_agv_legs_count"] for row in per_wagon.values() if row["completed"]
    )
    completed_expected = sum(
        row["expected_legs_count"] for row in per_wagon.values() if row["completed"]
    )
    completed_count = len(completed)
    counts = Counter(status_by_leg.values())
    discrepancies.sort(key=lambda row: (
        row["code"], -1 if row["wagon_id"] is None else row["wagon_id"],
        "" if row["leg_key"] is None else row["leg_key"],
        -1 if row["job_id"] is None else row["job_id"], row["detail"],
    ))
    return {
        "valid": not discrepancies,
        "observation_cutoff_s": cutoff,
        "expected_legs_count": expected_count,
        "released_legs_count": released_count,
        "verified_agv_legs_count": verified,
        "agv_required_coverage_pct": 100.0 * verified / expected_count if expected_count else 0.0,
        "unreleased_legs_count": counts["unreleased"],
        "released_unfinished_legs_count": counts["released_unstarted"] + counts["in_transit"],
        "released_unstarted_legs_count": counts["released_unstarted"],
        "in_transit_legs_count": counts["in_transit"],
        "invalid_legs_count": counts["invalid"],
        "completed_cohort_wagons": completed_count,
        "completed_cohort_expected_legs_count": completed_expected,
        "completed_cohort_verified_agv_legs_count": completed_verified,
        "completed_cohort_agv_required_coverage_pct": (
            100.0 * completed_verified / completed_expected if completed_expected else None
        ),
        "completed_cohort_coverage_unavailable_reason": (
            None if completed_expected else "no completed wagons with expected legs"
        ),
        "engine_milestone_counts": {
            "picked": milestone_counts["picked"],
            "delivered": milestone_counts["delivered"],
        },
        "orphan_event_count": orphan_event_count,
        "malformed_event_count": malformed_event_count,
        "discrepancy_count": len(discrepancies),
        "discrepancies": discrepancies,
        "per_wagon": per_wagon,
        "evidence_scope": (
            "Observed engine picked/delivered milestones cross-checked with actual job binding, "
            "independent BOM/routing, demand receipts, and part-level custody receipts"
        ),
        "unobserved_facts": [
            "Engine milestone tuples do not independently encode cargo part IDs, parent/wagon identity, or endpoints; those facts are reconciled through bound Transport fields and custody receipts.",
            "Internal receipt consistency is not external certification of unlogged physical handling or real-world serial identity.",
        ],
    }


__all__ = ("reconcile_physical_receipts",)
