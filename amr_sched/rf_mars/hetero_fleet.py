"""Fleet parameters are uncalibrated assumptions. Payload, footprint and seats have distinct units."""

from dataclasses import dataclass
from math import ceil, sqrt
from types import MappingProxyType

from .schema import Arc, BRANCHES

PAYLOAD_UNITS = MappingProxyType({"bogie": 10, "wheelset": 5, "coupler": 4, "brake_valve": 1})


@dataclass(frozen=True)
class VehicleClass:
    name: str
    speed_mps: float
    accel_mps2: float
    capacity: int
    footprint: int
    dock_s: int
    compatible: frozenset[str]

    def permits(self, component: str, payload: int) -> bool:
        return component in self.compatible and 0 < payload <= self.capacity

    def travel_s(self, arc: Arc) -> int:
        speed = min(self.speed_mps, arc.speed_limit_mps)
        ramp_distance = speed ** 2 / self.accel_mps2
        if arc.length_m <= ramp_distance:
            duration = 2 * sqrt(arc.length_m / self.accel_mps2)
        else:
            duration = 2 * speed / self.accel_mps2 + (arc.length_m - ramp_distance) / speed
        return max(1, ceil(duration))


HEAVY = VehicleClass("Heavy", 0.6, 0.3, 10, 3, 60, frozenset(BRANCHES))
MEDIUM = VehicleClass("Medium", 1.0, 0.5, 5, 2, 30, frozenset(BRANCHES[1:]))
LIGHT = VehicleClass("Light", 1.5, 0.8, 1, 1, 15, frozenset({"brake_valve"}))
CLASSES = (HEAVY, MEDIUM, LIGHT)


def fleet_mix(size: int) -> tuple[VehicleClass, ...]:
    """Repeat a fixed 25/50/25 mix so fleet sizes share class-ID prefixes."""
    if size < 1:
        raise ValueError("Fleet size must be positive")
    pattern = (HEAVY, MEDIUM, LIGHT, MEDIUM)
    return tuple(pattern[i % len(pattern)] for i in range(size))


def capability_matrix(classes: tuple[VehicleClass, ...], tasks: list[tuple[str, int]]) -> list[list[int]]:
    return [[int(vehicle.permits(component, payload)) for component, payload in tasks]
            for vehicle in classes]
