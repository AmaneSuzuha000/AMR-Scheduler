"""MesoTE-Flow: Cross-Layer Deadline-Budgeted Lifelong MAPD core package.

This package promotes the frozen MesoTE-Flow dispatch, mesoscopic shadow-pricing,
and VDA 5050 Base/Horizon braking-aware hysteresis engine (`core.py`, frozen
SHA-256 ``c83df44d487bb1d74f5ddcf5c1b58e5e641721c3e33a2e1ec55e6d799dad5d29``).
"""
from __future__ import annotations

import hashlib
import pathlib

from amr_sched.mesoteflow.core import (
    CONTINUOUS_POLICIES,
    DISCRETE_POLICIES,
    DROP,
    FULL,
    NO_BASE,
    NO_DISCRETE_ETA,
    NO_DISCRETE_HYST,
    NO_KINEMATIC_ETA,
    NO_PHYS_HYST,
    NO_ROUTE_HYST,
    NO_SHADOW,
    P,
    PICK,
    Agent,
    Audit,
    Decision,
    Geometry,
    MesoTEFlow,
    Online,
    Parameters,
    RoutePrices,
    braking_distance,
    heading,
    horizon_score,
    nominal_travel,
    phase_distance,
    physical_arrivals,
    physical_switch_cost,
    progress_switch_cost,
    restore,
    rounded_time,
    run_time,
    search,
    task_cost,
    timed_arrivals,
)

FROZEN_CORE_SHA256 = "c83df44d487bb1d74f5ddcf5c1b58e5e641721c3e33a2e1ec55e6d799dad5d29"


def verify_frozen_core_sha256() -> tuple[bool, str]:
    """Verify LF-normalized SHA-256 of ``amr_sched/mesoteflow/core.py``."""
    core_path = pathlib.Path(__file__).with_name("core.py")
    digest = hashlib.sha256(core_path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    return (digest == FROZEN_CORE_SHA256, digest)


__all__ = [
    "FROZEN_CORE_SHA256",
    "verify_frozen_core_sha256",
    "Parameters",
    "P",
    "FULL",
    "NO_SHADOW",
    "NO_DISCRETE_ETA",
    "NO_DISCRETE_HYST",
    "NO_BASE",
    "NO_PHYS_HYST",
    "NO_KINEMATIC_ETA",
    "NO_ROUTE_HYST",
    "DISCRETE_POLICIES",
    "CONTINUOUS_POLICIES",
    "PICK",
    "DROP",
    "Geometry",
    "Online",
    "Agent",
    "Audit",
    "RoutePrices",
    "Decision",
    "MesoTEFlow",
    "phase_distance",
    "heading",
    "braking_distance",
    "rounded_time",
    "run_time",
    "physical_switch_cost",
    "progress_switch_cost",
    "horizon_score",
    "restore",
    "search",
    "physical_arrivals",
    "timed_arrivals",
    "nominal_travel",
    "task_cost",
]
