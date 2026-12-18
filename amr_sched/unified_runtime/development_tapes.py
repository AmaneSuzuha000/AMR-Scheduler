"""Frozen Stage-I D2 development inputs; no scores, holdouts, or field data.

F1 is intentional: the driver's T1 profile overrides every wagon duration with one
nominal stage constant, so it cannot realize entity-keyed duration streams.  These
small F1 profiles are uncalibrated development assumptions, not T1/T2 evidence.
"""
from __future__ import annotations

import copy
import json
import random
from collections.abc import Iterable, Mapping
from hashlib import sha256
from typing import Any

TAPE_SCHEMA_VERSION = "stage-i3-d2-development-tape/2"
TAPE_SET_SCHEMA_VERSION = "stage-i3-d2-development-tapes/2"
TIMING_PROFILE = "F1_default"
WORKLOADS = ("nominal", "peak", "disruption")
DEVELOPMENT_SEEDS = {
    "nominal": (73101, 73102, 73103, 73104, 73105),
    "peak": (73201, 73202, 73203, 73204, 73205),
    "disruption": (73301, 73302, 73303, 73304, 73305),
}
# Relative patterns are authored before any policy execution.  Disruption tuples
# are scheduled arrivals; the matching interruption below creates actual arrivals.
RELEASE_PATTERNS = {
    "nominal": (
        (0, 7200, 14400, 21600),
        (0, 6900, 14100, 21900),
        (0, 7500, 14700, 21300),
        (0, 6600, 13800, 22200),
        (0, 7800, 15000, 21000),
    ),
    "peak": (
        (0, 0, 300, 300, 600, 600),
        (0, 120, 120, 360, 480, 480),
        (0, 0, 180, 420, 420, 540),
        (0, 60, 240, 240, 360, 720),
        (0, 0, 0, 300, 600, 600),
    ),
    "disruption": (
        (0, 300, 3600, 3900, 14400, 14700),
        (0, 600, 4200, 4500, 15000, 15300),
        (0, 240, 3000, 3300, 10800, 11100),
        (0, 900, 5400, 5700, 16200, 16500),
        (0, 120, 2400, 2700, 13200, 13500),
    ),
}
INTERRUPTIONS = {
    1: (3600, 7200),
    2: (4000, 7600),
    3: (3000, 6200),
    4: (5200, 9000),
    5: (2400, 6800),
}
DURATION_BOUNDS = {
    "disassembly": (18, 30),
    "bogie": (60, 100),
    "wheelset": (120, 200),
    "coupler": (60, 100),
    "brake_valve": (25, 45),
    "assembly": (18, 30),
}


class DevelopmentTapeError(ValueError):
    """A development tape is malformed, unbound, or not an independent input."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise DevelopmentTapeError(message)


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value: Any) -> str:
    return sha256(_canonical(value).encode("utf-8")).hexdigest()


def local_rng(seed: int, entity: int, stage: str, visit: int, event: str) -> random.Random:
    """Return an independent local stream; iteration order cannot change a draw."""
    _require(type(seed) is int and type(entity) is int and type(visit) is int,
             "RNG seed/entity/visit must be integers")
    _require(entity >= 0 and visit >= 0 and bool(stage) and bool(event),
             "RNG key is incomplete")
    key = _canonical([TAPE_SCHEMA_VERSION, seed, entity, stage, visit, event])
    return random.Random(int.from_bytes(sha256(key.encode("utf-8")).digest()[:16], "big"))


def _duration(seed: int, wagon_id: int, stage: str) -> int:
    lo, hi = DURATION_BOUNDS[stage]
    return local_rng(seed, wagon_id, stage, 0, "causal_process_duration").randint(lo, hi)


def _build_tape(workload: str, index: int) -> dict[str, Any]:
    seed = DEVELOPMENT_SEEDS[workload][index - 1]
    scheduled = RELEASE_PATTERNS[workload][index - 1]
    interruption = None
    if workload == "disruption":
        start, end = INTERRUPTIONS[index]
        interruption = {
            "event_id": "arrival-interruption-0",
            "event_kind": "exogenous_arrival_interruption",
            "start_s": start,
            "end_s": end,
            "catch_up": "interrupted scheduled arrivals release together at end_s",
            "vehicle_fault": False,
            "resource_fault": False,
            "delayed_fault_api_used": False,
        }
    wagons = []
    for wagon_id, scheduled_s in enumerate(scheduled):
        release_s = scheduled_s
        if interruption is not None and interruption["start_s"] <= scheduled_s < interruption["end_s"]:
            release_s = interruption["end_s"]
        durations = {stage: _duration(seed, wagon_id, stage) for stage in DURATION_BOUNDS}
        wagons.append({
            "id": wagon_id,
            "scheduled_arrival_s": scheduled_s,
            "release_s": release_s,
            "external_arrival_s": release_s,
            "arrival_delay_s": release_s - scheduled_s,
            "disassembly_s": durations["disassembly"],
            "service_s": [
                durations["bogie"], durations["wheelset"],
                durations["coupler"], durations["brake_valve"],
            ],
            "assembly_s": durations["assembly"],
            "duration_rng_keys": {
                stage: [seed, wagon_id, stage, 0, "causal_process_duration"]
                for stage in DURATION_BOUNDS
            },
        })
    tape = {
        "schema_version": TAPE_SCHEMA_VERSION,
        "tape_id": f"DEV-{workload}-{index}",
        "workload": workload,
        "stream_seed": seed,
        "stream_index": index,
        "timing_profile": TIMING_PROFILE,
        "timing_provenance": "uncalibrated F1 development durations; not T1/T2 timing evidence",
        "background": [],
        "wagons": wagons,
        "arrival_interruptions": [] if interruption is None else [interruption],
        "arrival_provenance": "authored exogenous model input; not an external field measurement",
        "scorer_input_rule": "only arrivals already inducted at the actual tick enter the policy projection",
    }
    tape["normalized_content_sha256"] = normalized_tape_digest(tape)
    return tape


def normalized_tape_content(tape: Mapping[str, Any]) -> dict[str, Any]:
    """Remove labels/seeds/absolute origin while retaining every causal realization."""
    _require(isinstance(tape, Mapping) and isinstance(tape.get("wagons"), list),
             "Tape must contain a wagon list")
    wagons = tape["wagons"]
    _require(bool(wagons), "Tape must not be empty")
    try:
        origin = min(int(row["scheduled_arrival_s"]) for row in wagons)
        normalized_wagons = [{
            "id": row["id"],
            "scheduled_arrival_s": row["scheduled_arrival_s"] - origin,
            "release_s": row["release_s"] - origin,
            "external_arrival_s": row["external_arrival_s"] - origin,
            "disassembly_s": row["disassembly_s"],
            "service_s": list(row["service_s"]),
            "assembly_s": row["assembly_s"],
        } for row in wagons]
        interruptions = [{
            "event_kind": row["event_kind"],
            "start_s": row["start_s"] - origin,
            "end_s": row["end_s"] - origin,
            "catch_up": row["catch_up"],
            "vehicle_fault": row["vehicle_fault"],
            "resource_fault": row["resource_fault"],
            "delayed_fault_api_used": row["delayed_fault_api_used"],
        } for row in tape.get("arrival_interruptions", [])]
    except (KeyError, TypeError, ValueError) as exc:
        raise DevelopmentTapeError(f"Tape content is incomplete: {exc}") from exc
    return {
        "timing_profile": tape.get("timing_profile"),
        "wagons": normalized_wagons,
        "arrival_interruptions": interruptions,
    }


def normalized_tape_digest(tape: Mapping[str, Any]) -> str:
    return _digest(normalized_tape_content(tape))


def duplicate_normalized_digests(tapes: Iterable[Mapping[str, Any]]) -> dict[str, list[str]]:
    """Group duplicates by causal content, ignoring metadata and absolute shifts."""
    groups: dict[str, list[str]] = {}
    for tape in tapes:
        digest = normalized_tape_digest(tape)
        groups.setdefault(digest, []).append(str(tape.get("tape_id", "<missing>")))
    return {key: ids for key, ids in groups.items() if len(ids) > 1}


def _build_tapes() -> dict[str, dict[str, Any]]:
    tapes = {
        f"DEV-{workload}-{index}": _build_tape(workload, index)
        for workload in WORKLOADS for index in range(1, 6)
    }
    validate_development_tape_set(tapes, check_bindings=False)
    return tapes


def development_tapes() -> dict[str, dict[str, Any]]:
    return copy.deepcopy(_AUTHORED_TAPES)


def get_development_tape(tape_id: str) -> dict[str, Any]:
    _require(tape_id in _AUTHORED_TAPES, f"Unknown development tape {tape_id!r}")
    return copy.deepcopy(_AUTHORED_TAPES[tape_id])


def validate_development_tape(tape: Mapping[str, Any]) -> None:
    _require(isinstance(tape, Mapping), "Development tape must be a mapping")
    tape_id = tape.get("tape_id")
    _require(tape_id in _AUTHORED_TAPES, f"Unbound development tape {tape_id!r}")
    expected = _AUTHORED_TAPES[tape_id]
    _require(tape.get("normalized_content_sha256") == normalized_tape_digest(tape),
             f"{tape_id} normalized content fingerprint differs")
    _require(dict(tape) == expected, f"{tape_id} differs from its frozen authored binding")


def validate_development_tape_set(
    tapes: Mapping[str, Mapping[str, Any]] | Iterable[Mapping[str, Any]],
    *, check_bindings: bool = True,
) -> None:
    values = list(tapes.values()) if isinstance(tapes, Mapping) else list(tapes)
    _require(len(values) == 15, "D2 development set must contain exactly 15 tapes")
    ids = [row.get("tape_id") for row in values]
    _require(len(set(ids)) == 15, "D2 development tape IDs are not unique")
    _require(not duplicate_normalized_digests(values),
             "D2 tapes contain metadata-only or absolute-shift duplicates")
    for workload in WORKLOADS:
        rows = [row for row in values if row.get("workload") == workload]
        _require(len(rows) == 5 and len({row.get("stream_seed") for row in rows}) == 5,
                 f"{workload} does not have five independent seeded streams")
    if check_bindings:
        for tape in values:
            validate_development_tape(tape)


_AUTHORED_TAPES = _build_tapes()
D2_DEVELOPMENT_TAPES = development_tapes()

__all__ = (
    "D2_DEVELOPMENT_TAPES", "DEVELOPMENT_SEEDS", "DURATION_BOUNDS",
    "DevelopmentTapeError", "INTERRUPTIONS", "RELEASE_PATTERNS",
    "TAPE_SCHEMA_VERSION", "TAPE_SET_SCHEMA_VERSION", "TIMING_PROFILE", "WORKLOADS",
    "development_tapes", "duplicate_normalized_digests", "get_development_tape",
    "local_rng", "normalized_tape_content", "normalized_tape_digest",
    "validate_development_tape", "validate_development_tape_set",
)
