"""Immutable graph schema. Vehicle slots and footprint units are separate constraints."""

from dataclasses import dataclass, field
from hashlib import sha256
import json
import math
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

ROOT = Path(__file__).resolve().parents[2]
FROZEN_MAP01 = ROOT / "scenes" / "rail_freight_workshop_v1.json"
FROZEN_MAP02 = ROOT / "tools" / "wheelset_scene" / "workshop_v2_layout.py"
BRANCHES = ("bogie", "wheelset", "coupler", "brake_valve")
STAGES = ("disassembly", *BRANCHES, "assembly")
EVIDENCE_LEVEL = "F1_uncalibrated_parametric"


@dataclass(frozen=True)
class Zone:
    id: str
    name_zh: str
    kind: str
    polygon: tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class Capacity:
    slots: int
    units: int

    def __post_init__(self):
        if self.slots < 1 or self.units < 1:
            raise ValueError("Resource capacities must be positive")

    def fits(self, slots: int, units: int) -> bool:
        return slots <= self.slots and units <= self.units


@dataclass(frozen=True)
class Node:
    id: str
    x: float
    y: float
    zone: str
    kind: str
    capacity: Capacity


@dataclass(frozen=True)
class Arc:
    source: str
    target: str
    resource: str
    length_m: float
    speed_limit_mps: float
    capacity: Capacity
    max_vehicle_units: int = 3

    def __post_init__(self):
        if (not math.isfinite(self.length_m) or not math.isfinite(self.speed_limit_mps)
                or min(self.length_m, self.speed_limit_mps, self.max_vehicle_units) <= 0):
            raise ValueError("Arc dimensions and speed must be finite and positive")


@dataclass(frozen=True)
class BlockageModel:
    count: int
    duration_s: tuple[int, int]
    resources: tuple[str, ...]

    def __post_init__(self):
        if self.count < 1 or not 1 <= self.duration_s[0] <= self.duration_s[1] or not self.resources:
            raise ValueError("Invalid blockage model")


@dataclass(frozen=True)
class Topology:
    name: str
    zones: tuple[Zone, ...]
    nodes: Mapping[str, Node]
    arcs: tuple[Arc, ...]
    facilities: Mapping[str, tuple[str, ...]]
    staging: tuple[str, ...]
    blockages: BlockageModel | None = None
    source_sha256: str | None = None
    outgoing: Mapping[str, tuple[Arc, ...]] = field(init=False, repr=False)
    resources: Mapping[str, Capacity] = field(init=False, repr=False)

    def __post_init__(self):
        nodes = dict(self.nodes)
        facilities = {key: tuple(value) for key, value in self.facilities.items()}
        zone_ids = {zone.id for zone in self.zones}
        if (len(zone_ids) != len(self.zones)
                or any(key != node.id or node.zone not in zone_ids for key, node in nodes.items())):
            raise ValueError("Invalid node or zone identity")
        if (set(facilities) != set(STAGES)
                or any(not endpoints or set(endpoints) - nodes.keys() for endpoints in facilities.values())
                or set(self.staging) - nodes.keys()):
            raise ValueError("Missing or invalid facilities or staging nodes")
        outgoing = {name: [] for name in nodes}
        resources = {node_resource(n): node.capacity for n, node in nodes.items()}
        corridor_endpoints = {}
        for arc in self.arcs:
            if (arc.source not in nodes or arc.target not in nodes or arc.source == arc.target
                    or not arc.resource.startswith("lane:")):
                raise ValueError(f"Invalid arc {arc}")
            endpoints = frozenset((arc.source, arc.target))
            if (resources.setdefault(arc.resource, arc.capacity) != arc.capacity
                    or corridor_endpoints.setdefault(arc.resource, endpoints) != endpoints):
                raise ValueError(f"Inconsistent shared corridor {arc.resource}")
            outgoing[arc.source].append(arc)
        if self.blockages and any(key not in corridor_endpoints for key in self.blockages.resources):
            raise ValueError("Blockage resources must be corridor lanes")
        object.__setattr__(self, "nodes", MappingProxyType(nodes))
        object.__setattr__(self, "facilities", MappingProxyType(facilities))
        object.__setattr__(self, "resources", MappingProxyType(resources))
        object.__setattr__(self, "outgoing", MappingProxyType({
            key: tuple(sorted(value, key=lambda arc: (arc.target, arc.resource)))
            for key, value in outgoing.items()
        }))


def node_resource(node: str) -> str:
    return f"node:{node}"


def read_frozen_map01(path: Path = FROZEN_MAP01) -> tuple[dict, str]:
    data = path.read_bytes().replace(b"\r\n", b"\n")
    scene = json.loads(data)
    if scene["scene_id"] != "rail_freight_workshop_v1" or scene["schema_version"] != 1:
        raise ValueError("Expected the MAP-01 v1 source schema")
    return scene, sha256(data).hexdigest()
