"""Auditable necessary capacity bounds for the serialized nine-part driver.

This module is deliberately scoped to ``single_part``/``nested_blocks`` with
T1 timing, a 24-hour open calendar, no repairs, and no joint execution.  Travel
bounds relax node dwell, dock service, contention, empty travel and path
permissions; they are not route-time predictions.  All admission and interval
arithmetic uses integer milliseconds and all travel arithmetic integer seconds.
"""
from __future__ import annotations

import heapq
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations
from math import isfinite
from typing import Any

from amr_sched.unified_runtime.physical_bom import BatchingContract, expected_legs_for_wagon

STAGE_WORK_S = {
    "disassembly": 600,
    "bogie_disassemble": 600,
    "bogie_core": 1200,
    "bogie_reassemble": 600,
    "wheelset": 4560,
    "coupler": 1200,
    "brake_valve": 600,
    "assembly": 600,
}
STAGES = tuple(STAGE_WORK_S)
CERTIFICATE_SCHEMA = "stage-j.capacity-certificate.v1"
INTERIOR_STAGES = frozenset(STAGES) - {"disassembly", "assembly"}


class CertificateError(ValueError):
    """A realized observation contradicts a necessary bound."""


@dataclass(frozen=True, slots=True)
class LoadedLegBound:
    """One relaxed loaded movement and all eligible class/path witnesses."""

    leg_key: str
    origin: str
    destination: str
    eligible_classes: tuple[str, ...]
    minimum_travel_s: int | None
    class_costs_s: dict[str, int | None]
    witnesses: dict[str, Any]

    def as_record(self) -> dict[str, Any]:
        return {
            "leg_key": self.leg_key,
            "endpoints": [self.origin, self.destination],
            "eligible_classes": list(self.eligible_classes),
            "t_l_s": self.minimum_travel_s,
            "class_costs_s": dict(self.class_costs_s),
            "shortest_path_witnesses": self.witnesses,
            "relaxation": "directed arcs; travel_s only; no node dwell, dock, contention or empty move",
        }


def _offer_values(offers: Sequence[Any]) -> list[tuple[int, int]]:
    """Normalize only public ``(wagon_id, arrival_s)`` or mapping records."""
    rows: list[tuple[int, int]] = []
    if isinstance(offers, Mapping):
        offers = list(offers.items())
    for offer in offers:
        if isinstance(offer, Mapping):
            if "wagon_id" not in offer or not ("arrival_s" in offer or "release_s" in offer):
                raise ValueError("offer mappings require wagon_id and arrival_s/release_s")
            wagon_id = offer["wagon_id"]
            release = offer.get("arrival_s", offer.get("release_s"))
        else:
            if not isinstance(offer, Sequence) or isinstance(offer, (str, bytes)) or len(offer) != 2:
                raise ValueError("offers require unambiguous (wagon_id, arrival_s) pairs")
            wagon_id, release = offer
        if type(wagon_id) is not int or isinstance(release, bool) or not isfinite(float(release)):
            raise ValueError("offers require integer wagon IDs and finite arrivals")
        release_ms = int(round(float(release) * 1000.0))
        if abs(float(release) * 1000.0 - release_ms) > 1e-6:
            raise ValueError("arrival tapes must be exact to integer milliseconds")
        rows.append((release_ms, wagon_id))
    if len({wagon_id for _, wagon_id in rows}) != len(rows):
        raise ValueError("offer wagon IDs must be unique")
    return sorted(rows)


def forced_disassembly_admissions(
    offers: Sequence[Any], capacity: int, *, horizon_s: float = 86400.0,
) -> dict[int, int]:
    """Return exact FIFO work-conserving admission times in milliseconds.

    The predecessor is the admission b_D positions earlier in ``(arrival,id)``
    order.  No unobserved queueing delay is substituted for the forced recurrence.
    """
    if type(capacity) is not int or capacity < 1:
        raise ValueError("disassembly capacity must be a positive integer")
    return _forced_admissions_ms(_offer_values(offers), capacity, _horizon_ms(horizon_s))


def _forced_admissions_ms(
    rows: Sequence[tuple[int, int]], capacity: int, horizon_ms: int,
) -> dict[int, int]:
    """Recurrence on already normalized integer-millisecond ``(release,id)`` rows."""
    result: dict[int, int] = {}
    eligible_rows = [(release, wagon) for release, wagon in rows if 0 <= release < horizon_ms]
    for index, (release_ms, wagon_id) in enumerate(eligible_rows):
        predecessor = result[eligible_rows[index - capacity][1]] if index >= capacity else -10**30
        result[wagon_id] = max(release_ms, predecessor + 600_000)
    return result


def dijkstra_travel_witness(topology: Any, vehicle: Any, origin: str, destination: str) -> dict[str, Any]:
    """Exact Dijkstra on directed arcs with only ``vehicle.travel_s(arc)`` weights."""
    if origin not in topology.nodes or destination not in topology.nodes:
        raise ValueError("loaded-leg endpoint is not a topology node")
    distances = {origin: 0}
    settled: set[str] = set()
    previous: dict[str, Any] = {}
    queue = [(0, origin)]
    while queue:
        distance, node = heapq.heappop(queue)
        if node in settled:
            continue
        settled.add(node)
        for arc in topology.outgoing[node]:
            if arc.target in settled:
                continue
            weight = vehicle.travel_s(arc)
            if type(weight) is not int or weight < 0:
                raise ValueError("vehicle.travel_s must return a nonnegative integer")
            candidate = distance + weight
            if candidate < distances.get(arc.target, 10**100):
                distances[arc.target] = candidate
                previous[arc.target] = arc
                heapq.heappush(queue, (candidate, arc.target))
    if destination not in distances:
        return {"distance_s": None, "distance_labels_s": {
            name: distances[name] for name in sorted(settled)
        }, "arcs": []}
    path: list[Any] = []
    node = destination
    while node != origin:
        arc = previous[node]
        path.append(arc)
        node = arc.source
    path.reverse()
    return {
        "distance_s": distances[destination],
        "distance_labels_s": {name: distances[name] for name in sorted(settled)},
        "distance_labels_semantics": "all reachable labels settled; destination shortest path is exact",
        "arcs": [
            {
                "source": arc.source, "target": arc.target, "resource": arc.resource,
                "travel_s": vehicle.travel_s(arc),
            }
            for arc in path
        ],
    }


def relaxed_loaded_leg_bound(
    topology: Any, vehicles: Sequence[Any], leg: Any, origin: str, destination: str,
) -> LoadedLegBound:
    """Evaluate every positive-count eligible class; empty eligibility stays explicit."""
    class_costs: dict[str, int | None] = {}
    witnesses: dict[str, Any] = {}
    for vehicle in sorted(vehicles, key=lambda row: row.name):
        if not vehicle.permits(leg.kind, leg.payload_units):
            continue
        witness = dijkstra_travel_witness(topology, vehicle, origin, destination)
        class_costs[vehicle.name] = witness["distance_s"]
        witnesses[vehicle.name] = witness
    finite = [cost for cost in class_costs.values() if cost is not None]
    finite_classes = tuple(name for name, cost in class_costs.items() if cost is not None)
    return LoadedLegBound(
        leg.leg_key, origin, destination, finite_classes,
        min(finite) if finite else None, class_costs, witnesses,
    )


def leg_endpoints(facilities: Mapping[str, str], leg: Any) -> tuple[str, str]:
    """Mirror the driver's single-part nested facility induction exactly."""
    if leg.phase == "outbound":
        return facilities["disassembly"], facilities[leg.kind]
    if leg.phase == "nested_outbound":
        return facilities["bogie"], facilities["wheelset"]
    if leg.phase == "nested_return":
        return facilities["wheelset"], facilities["bogie"]
    if leg.phase == "return":
        return facilities[leg.kind], facilities["assembly"]
    raise ValueError(f"unknown loaded-leg phase: {leg.phase!r}")


def critical_path_lower_bound(leg_bounds: Sequence[LoadedLegBound]) -> dict[str, Any]:
    """Compute the exact optimistic fork/join critical path in seconds."""
    by_key = {row.leg_key: row for row in leg_bounds}
    if len(by_key) != 18 or len(leg_bounds) != 18:
        raise ValueError("single-part nested critical path requires exactly 18 unique legs")

    def travel(fragment: str, phase: str) -> int | None:
        matches = [row for key, row in by_key.items()
                   if fragment in key and key.endswith(":" + phase)]
        if len(matches) != 1:
            raise ValueError(f"critical-path leg is not unique: {fragment}/{phase}")
        return matches[0].minimum_travel_s

    bogies: dict[str, Any] = {}
    branches: list[int] = []
    for bogie in (1, 2):
        out = next(
            row.minimum_travel_s for key, row in by_key.items()
            if f"/B{bogie}:" in key and key.endswith(":outbound")
        )
        ret = next(
            row.minimum_travel_s for key, row in by_key.items()
            if f"/B{bogie}:" in key and key.endswith(":return")
        )
        wheelsets = []
        for wheelset in (1, 2):
            fragment = f"/B{bogie}/WS{wheelset}:"
            wout = next(row.minimum_travel_s for key, row in by_key.items()
                        if fragment in key and key.endswith(":nested_outbound"))
            wret = next(row.minimum_travel_s for key, row in by_key.items()
                        if fragment in key and key.endswith(":nested_return"))
            wheelsets.append({
                "wheelset": wheelset, "t_out_s": wout, "service_s": 1140, "t_return_s": wret,
                "path_s": None if wout is None or wret is None else wout + 1140 + wret,
            })
        values = [out, ret, *(row["path_s"] for row in wheelsets)]
        duration = None if any(value is None for value in values) else (
            out + 300 + max(600, *(row["path_s"] for row in wheelsets)) + 300 + ret
        )
        bogies[f"B{bogie}"] = {
            "t_out_s": out, "bogie_disassemble_s": 300, "bogie_core_s": 600,
            "wheelsets": wheelsets, "bogie_reassemble_s": 300, "t_return_s": ret,
            "duration_s": duration,
        }
        if duration is not None:
            branches.append(duration)
    direct: dict[str, Any] = {}
    for component in ("C1", "C2", "V1"):
        out = next(row.minimum_travel_s for key, row in by_key.items()
                   if f"/{component}:" in key and key.endswith(":outbound"))
        ret = next(row.minimum_travel_s for key, row in by_key.items()
                   if f"/{component}:" in key and key.endswith(":return"))
        value = None if out is None or ret is None else out + 600 + ret
        direct[component] = {"t_out_s": out, "service_s": 600, "t_return_s": ret, "duration_s": value}
        if value is not None:
            branches.append(value)
    p_min_s = 600 + max(branches) + 600 if len(branches) == 5 else None
    return {
        "P_min_s": p_min_s,
        "prefix_s": 600,
        "tail_s": 600,
        "bogies": bogies,
        "direct_branches": direct,
        "critical_path_nodes": (
            ["disassembly", max((*bogies, *direct), key=lambda name: (
                bogies[name]["duration_s"] if name in bogies else direct[name]["duration_s"]
            ) or -1), "assembly"]
            if p_min_s is not None else []
        ),
        "leg_durations_s": {row.leg_key: row.minimum_travel_s for row in leg_bounds},
        "formula": "600+max(B1,B2,C1,C2,V1)+600; B=tout+300+max(600,max_j(tout+1140+tret))+300+tret",
    }


def _cut(
    eligible: Sequence[int], windows_ms: Mapping[int, tuple[int, int]],
    costs_s: Mapping[int, int], capacity: int, endpoints_ms: Sequence[int],
    resource: str,
) -> dict[str, Any]:
    best: dict[str, Any] | None = None
    tied: list[dict[str, Any]] = []
    distinct = sorted(set(endpoints_ms))
    for left_index, left in enumerate(distinct):
        for right in distinct[left_index + 1:]:
            if right <= left:
                continue
            inside = [wagon for wagon in eligible
                      if windows_ms[wagon][0] >= left and windows_ms[wagon][1] <= right]
            sorted_costs = sorted((costs_s[wagon], wagon) for wagon in inside)
            total = 0
            fitted: list[int] = []
            for cost, wagon in sorted_costs:
                if total + cost <= capacity * (right - left) // 1000:
                    total += cost
                    fitted.append(wagon)
                else:
                    break
            bound = len(eligible) - len(inside) + len(fitted)
            witness = {
                "resource": resource, "interval_ms": [left, right],
                "bound": bound, "eligible_count": len(eligible),
                "exclusions": [wagon for wagon in eligible if wagon not in set(inside)],
                "contained_wagon_ids": inside, "sorted_costs_s": [cost for cost, _ in sorted_costs],
                "capacity_rate": capacity, "capacity_ms": capacity * (right - left),
                "m": len(fitted), "fitted_wagon_ids": fitted, "fitted_cost_ms": total * 1000,
            }
            if best is None or bound < best["bound"]:
                best, tied = witness, [witness]
            elif bound == best["bound"]:
                tied.append(witness)
    if best is None:
        raise ValueError("energetic cuts require at least two distinct endpoints")
    best["tied_witness_count"] = len(tied)
    best["tied_witnesses"] = [
        {"resource": row["resource"], "interval_ms": row["interval_ms"], "m": row["m"]}
        for row in tied[:64]
    ]
    return best


def _certificate_mode(
    offers_ms: Sequence[tuple[int, int]], admissions_ms: Mapping[int, int],
    leg_sets: Mapping[int, Sequence[LoadedLegBound]], critical: Mapping[int, Mapping[str, Any]],
    capacities: Mapping[str, int], fleet_counts: Mapping[str, int], horizon_ms: int,
    process_deadline: bool, screen_3h_eligibility: bool = False,
) -> dict[str, Any]:
    offers = [wagon for release, wagon in offers_ms if 0 <= release < horizon_ms and wagon in admissions_ms]
    eligible = [wagon for wagon in offers
                if all(row.minimum_travel_s is not None for row in leg_sets[wagon])
                and critical[wagon]["P_min_s"] is not None
                and (not screen_3h_eligibility or critical[wagon]["P_min_s"] <= 10800)
                and admissions_ms[wagon] + int(round(critical[wagon]["P_min_s"] * 1000))
                <= min(horizon_ms, admissions_ms[wagon] + (10_800_000 if process_deadline else horizon_ms))]
    exclusions = [
        {"wagon_id": wagon, "reason": "EMPTY_ELIGIBLE_CLASS" if any(
            row.minimum_travel_s is None for row in leg_sets[wagon]
        ) else "D_I_PLUS_P_MIN_EXCEEDS_DEADLINE"}
        for wagon in offers if wagon not in set(eligible)
    ]
    endpoints = {0, horizon_ms}
    for wagon in offers:
        endpoints.add(admissions_ms[wagon])
        endpoints.add(min(horizon_ms, admissions_ms[wagon] + (10_800_000 if process_deadline else horizon_ms)))
    cuts: list[dict[str, Any]] = []
    for stage in STAGES:
        interior = stage in INTERIOR_STAGES
        windows = {
            wagon: (
                admissions_ms[wagon] + (600_000 if interior else 0),
                min(horizon_ms, admissions_ms[wagon] + (10_800_000 if process_deadline else horizon_ms))
                - (600_000 if interior else 0),
            )
            for wagon in eligible
        }
        cuts.append(_cut(eligible, windows, dict.fromkeys(eligible, STAGE_WORK_S[stage]),
                         capacities[stage], sorted(endpoints), f"stage:{stage}"))
    classes = sorted(fleet_counts)
    fleet_cut_endpoints = sorted(endpoints | {
        endpoint for wagon in offers
        for endpoint in (admissions_ms[wagon] + 600_000,
                         min(horizon_ms, admissions_ms[wagon]
                             + (10_800_000 if process_deadline else horizon_ms)) - 600_000)
        if 0 <= endpoint <= horizon_ms
    })
    for size in range(1, len(classes) + 1):
        for subset in combinations(classes, size):
            chosen = frozenset(subset)
            costs = {
                wagon: sum(row.minimum_travel_s for row in leg_sets[wagon]
                           if row.minimum_travel_s is not None and frozenset(row.eligible_classes) <= chosen)
                for wagon in eligible
            }
            windows = {
                wagon: (
                    admissions_ms[wagon] + 600_000,
                    min(horizon_ms, admissions_ms[wagon] + (10_800_000 if process_deadline else horizon_ms)) - 600_000,
                ) for wagon in eligible
            }
            cuts.append(_cut(eligible, windows, costs, sum(fleet_counts[name] for name in subset),
                             sorted(fleet_cut_endpoints), "fleet:" + "+".join(subset)))
    binding = min(cuts, key=lambda row: (row["bound"], row["resource"], row["interval_ms"]))
    return {
        "max_ub": min(len(eligible), binding["bound"]),
        "eligible_wagon_ids": eligible,
        "exclusions": exclusions,
        "resource_cut_count": len(cuts),
        "binding_witness": binding,
    }


def _horizon_ms(horizon_s: float) -> int:
    if isinstance(horizon_s, bool) or not isinstance(horizon_s, (int, float)):
        raise ValueError("horizon must be finite positive seconds")
    if not isfinite(horizon_s) or horizon_s <= 0.0:
        raise ValueError("horizon must be finite positive seconds")
    value = horizon_s * 1000.0
    if abs(value - round(value)) > 1e-6:
        raise ValueError("horizon must be exact to integer milliseconds")
    return int(round(value))


def compute_capacity_bounds(
    offers: Sequence[Any], leg_sets: Mapping[int, Sequence[LoadedLegBound]],
    capacities: Mapping[str, int], fleet_counts: Mapping[str, int], *, horizon_s: float = 86400.0,
) -> dict[str, Any]:
    """Compute both admission certificates and separate completion/3h energetic cuts."""
    if set(capacities) != set(STAGES) or any(type(capacities[s]) is not int or capacities[s] < 1 for s in STAGES):
        raise ValueError("all eight actual driver capacities must be positive integers")
    if len(fleet_counts) != 5 or any(type(n) is not int or n < 0 for n in fleet_counts.values()):
        raise ValueError("exactly five nonnegative fleet-class counts are required")
    all_rows = _offer_values(offers)
    horizon_ms = _horizon_ms(horizon_s)
    rows = [(release, wagon) for release, wagon in all_rows if 0 <= release < horizon_ms]
    if any(wagon not in leg_sets for _, wagon in rows):
        raise ValueError("every offer requires its 18 relaxed loaded-leg bounds")
    critical = {wagon: critical_path_lower_bound(leg_sets[wagon]) for _, wagon in rows}
    forced = _forced_admissions_ms(rows, capacities["disassembly"], horizon_ms)
    unrestricted = {wagon: release for release, wagon in rows if 0 <= release < horizon_ms}
    conditional_a = _certificate_mode(rows, forced, leg_sets, critical, capacities,
                                      fleet_counts, horizon_ms, False)
    conditional_3 = _certificate_mode(rows, forced, leg_sets, critical, capacities,
                                      fleet_counts, horizon_ms, True)
    unrestricted_a = _certificate_mode(rows, unrestricted, leg_sets, critical, capacities,
                                       fleet_counts, horizon_ms, False)
    unrestricted_3 = _certificate_mode(rows, unrestricted, leg_sets, critical, capacities,
                                       fleet_counts, horizon_ms, False, True)
    return {
        "schema": CERTIFICATE_SCHEMA,
        "scope": {
            "driver": "_Physical9PartDriver", "batching_contract": "single_part",
            "process_topology_mode": "nested_blocks", "timing_profile": "T1_industry_timing",
            "shift_hours": 24, "repairs_outages": False, "evaluation_scope": "SCOPED_DIAGNOSTIC",
            "actuation_enabled": False, "field_acceptance": False, "formal_acceptance": False,
            "no_T2_claim": True, "physical_safety_shield": "UNKNOWN",
        },
        "time_unit": "integer_milliseconds_for_windows_and_integer_seconds_for_arc_travel",
        "horizon_s": horizon_s,
        "excluded_offer_ids": [wagon for release, wagon in all_rows if not 0 <= release < horizon_ms],
        "forced_disassembly_admission_ms": dict(sorted(forced.items())),
        "unrestricted_admission_ms": dict(sorted(unrestricted.items())),
        "wagon_legs": {str(wagon): [row.as_record() for row in leg_sets[wagon]] for _, wagon in rows},
        "critical_paths": {str(wagon): critical[wagon] for _, wagon in rows},
        "conditional_fifo": {
            "max_completed_ub": conditional_a["max_ub"],
            "max_within_3h_ub": min(conditional_a["max_ub"], conditional_3["max_ub"]),
            "completed": conditional_a, "within_3h": conditional_3,
        },
        "unrestricted_admission": {
            "max_completed_ub": unrestricted_a["max_ub"],
            "max_within_3h_ub": min(unrestricted_a["max_ub"], unrestricted_3["max_ub"]),
            "completed": unrestricted_a,
            "within_3h": unrestricted_3,
            "screening": "completion: release=r_i, deadline=H; 3h: additional P_min<=10800 eligibility",
        },
        "actual_capacities": dict(capacities),
        "fleet_counts": dict(fleet_counts),
    }


def build_driver_certificate(
    driver: Any, report: Any | None = None, event_log: Sequence[Sequence[Any]] | None = None,
) -> dict[str, Any]:
    """Derive a certificate from a real driver and optionally verify realized events."""
    config = driver.config
    required = (
        config.batching_contract == "single_part", config.process_topology_mode == "nested_blocks",
        config.timing_profile == "T1_industry_timing", config.shift_hours == 24,
        not config.enable_joint_repair, not config.enable_combined_execution,
    )
    if not all(required):
        raise ValueError("capacity certificate scope requires single-part nested T1, 24h open, no repairs")
    vehicles_by_name: dict[str, Any] = {}
    fleet_counts: Counter[str] = Counter()
    for agent in driver.engine.agents:
        fleet_counts[agent.vehicle.name] += 1
        vehicles_by_name[agent.vehicle.name] = agent.vehicle
    vehicles = [vehicles_by_name[name] for name in sorted(vehicles_by_name)]
    leg_sets: dict[int, list[LoadedLegBound]] = {}
    expected_keys: dict[int, set[str]] = {}
    ordered_wagons = sorted(driver.workload.wagons, key=lambda row: (row.release_s, row.id))
    eligible_wagons = [wagon for wagon in ordered_wagons if wagon.id in driver.eligible_wagon_ids]
    for index, wagon in enumerate(eligible_wagons):
        # Balanced ordered bays use the eligible induction index, not the wagon ID.
        facilities = driver._facilities_for(wagon, index)
        legs = expected_legs_for_wagon(wagon.id, BatchingContract.single_part("nested_blocks"))
        expected_keys[wagon.id] = {leg.leg_key for leg in legs}
        leg_sets[wagon.id] = [
            relaxed_loaded_leg_bound(driver.engine.topology, vehicles, leg, *leg_endpoints(facilities, leg))
            for leg in legs
        ]
    offers = [(wagon.id, wagon.release_s) for wagon in driver.workload.wagons]
    certificate = compute_capacity_bounds(offers, leg_sets, dict(driver.capacities),
                                          dict(fleet_counts), horizon_s=config.horizon_s)
    certificate["fleet"] = {
        "class_counts": dict(sorted(fleet_counts.items())),
        "carriers": [
            {"id": agent.id, "class": agent.vehicle.name, "home": agent.home}
            for agent in sorted(driver.engine.agents, key=lambda row: row.id)
        ],
        "fleet_model": config.fleet_model,
        "parking_note": "Fleet rescaling includes induced parking/home changes; not a carrier-count-only intervention.",
    }
    if report is not None:
        certificate["realized_validation"] = validate_realized_run(
            driver, report, certificate, event_log=event_log, expected_keys=expected_keys,
        )
    return certificate


def validate_realized_run(
    driver: Any, report: Any, certificate: Mapping[str, Any],
    *, event_log: Sequence[Sequence[Any]] | None = None,
    expected_keys: Mapping[int, set[str]] | None = None,
) -> dict[str, Any]:
    """Return, rather than suppress, every necessary-bound/structural violation."""
    reasons: list[str] = []
    checks: dict[str, Any] = {}
    forced = {int(key): value for key, value in certificate["forced_disassembly_admission_ms"].items()}
    admission_errors = []
    for row in report.wagon_records:
        wagon = int(row["wagon_id"])
        actual = row.get("disassembly_start_s")
        if actual is not None and wagon in forced:
            error = abs(float(actual) * 1000.0 - forced[wagon])
            if error > 0.001:
                admission_errors.append({"wagon_id": wagon, "actual_s": actual,
                                         "predicted_s": forced[wagon] / 1000.0})
    if admission_errors:
        reasons.append("CONDITIONAL_FIFO_ADMISSION_MISMATCH")
    checks["admission_errors"] = admission_errors
    leg_by_key = {
        row["leg_key"]: row
        for wagon in certificate["wagon_legs"].values() for row in wagon
    }
    milestones: dict[int, dict[str, float]] = {}
    for event in driver.engine.event_log if event_log is None else event_log:
        if len(event) >= 4 and event[1] in {"picked", "delivered"} and int(event[2]) in driver.job_legs:
            milestones.setdefault(int(event[2]), {})[str(event[1])] = float(event[0])
    leg_violations = []
    endpoint_mismatches = []
    for job_id, values in milestones.items():
        leg = driver.job_legs[job_id]
        if leg.leg_key not in leg_by_key:
            reasons.append("REALIZED_LEG_NOT_IN_CERTIFICATE")
            continue
        job = driver.engine.jobs[job_id]
        facilities = driver.wagons[leg.wagon_id].facilities
        origin, destination = leg_endpoints(facilities, leg)
        if (job.origin, job.destination) != (origin, destination):
            endpoint_mismatches.append(job_id)
        if "picked" in values and "delivered" in values:
            observed = values["delivered"] - values["picked"]
            lower = leg_by_key[leg.leg_key]["t_l_s"]
            if lower is not None and observed + 1e-9 < lower:
                leg_violations.append({"job_id": job_id, "leg_key": leg.leg_key,
                                       "observed_s": observed, "t_l_s": lower})
    if leg_violations:
        reasons.append("OBSERVED_LOADED_TRAVEL_BELOW_T_L")
    if endpoint_mismatches:
        reasons.append("REALIZED_LEG_ENDPOINT_MISMATCH")
    checks["loaded_leg_violations"] = leg_violations
    checks["endpoint_mismatches"] = endpoint_mismatches
    checks["completed_loaded_legs_checked"] = sum(
        "picked" in row and "delivered" in row for row in milestones.values()
    )
    if expected_keys is not None:
        for wagon, keys in expected_keys.items():
            released = {leg.leg_key for leg in driver.job_legs.values() if leg.wagon_id == wagon}
            if not released <= keys:
                reasons.append("RELEASED_LEDGER_NOT_DERIVED_SUBSET")
    process_violations = []
    for row in report.wagon_records:
        if row.get("assembly_completed_s") is not None:
            observed = row.get("process_turnaround_s")
            lower = certificate["critical_paths"][str(row["wagon_id"])]["P_min_s"]
            if observed is None or lower is None or observed + 1e-9 < lower:
                process_violations.append({"wagon_id": row["wagon_id"], "observed_s": observed, "P_min_s": lower})
    if process_violations:
        reasons.append("OBSERVED_PROCESS_BELOW_P_MIN")
    checks["process_violations"] = process_violations
    from amr_sched.stage_j.evidence import clock_window_facts
    summary = clock_window_facts(report.wagon_records, horizon_s=driver.config.horizon_s,
                                 putaway_observed=True)["summary"]
    conditional = certificate["conditional_fifo"]
    if summary.N_A > conditional["max_completed_ub"]:
        reasons.append("REALIZED_N_A_EXCEEDS_UB")
    if summary.N_3 > conditional["max_within_3h_ub"]:
        reasons.append("REALIZED_N_3_EXCEEDS_UB")
    if not (summary.N_S <= summary.N_3 <= summary.N_A <= len(driver.eligible_wagon_ids)):
        reasons.append("CLOCK_COUNT_INVARIANT")
    if summary.N_F is None or summary.N_F > summary.N_A:
        reasons.append("PUTAWAY_COUNT_INVARIANT")
    if report.collisions or report.exclusive_violations or report.deadlocks or driver.engine.headway_violations:
        reasons.append("SAFETY_COUNTER_NONZERO")
    if not report.physical_receipts.get("valid", False):
        reasons.append("PHYSICAL_RECEIPTS_INVALID")
    checks.update({
        "N_A": summary.N_A, "N_3": summary.N_3, "N_S": summary.N_S, "N_F": summary.N_F,
        "N_A_ub": conditional["max_completed_ub"], "N_3_ub": conditional["max_within_3h_ub"],
        "reason_codes": sorted(set(reasons)), "valid": not reasons,
    })
    return checks


__all__ = [
    "CERTIFICATE_SCHEMA", "CertificateError", "LoadedLegBound", "STAGES", "STAGE_WORK_S",
    "build_driver_certificate", "compute_capacity_bounds", "critical_path_lower_bound",
    "dijkstra_travel_witness", "forced_disassembly_admissions", "leg_endpoints",
    "relaxed_loaded_leg_bound", "validate_realized_run",
]
