"""AMR-Scheduler Shared Reusable Research Assets Registry (`M3 -> M4` Promotion).

Exposes verified platform infrastructure components without modifying any frozen
Task 0 files (`crates/spacetime_planner/`, `amr_sched/simulation.py`, etc.) or Track B.
"""

from __future__ import annotations

from amr_sched.platform.contracts import (
    ContinuousCorridorMotionAsset,
    DeterministicExogenousTraceAsset,
    GazeboExecutionAdapterAsset,
    NativePhysicalCoreAsset,
    PlatformAssetSpec,
    RAWSimOLiveConsoleAsset,
    RAWSimONativeBackendAsset,
    SequentialRLCoordinatorAsset,
    SymRawsimoClosedLoopAsset,
    TimeVaryingSafeIntervalPlannerAsset,
    TrackBCrossFidelityAsset,
)
from amr_sched.platform.registry import (
    PLATFORM_ASSET_REGISTRY,
    STAGE2_ASSET_REGISTRY,
    get_asset_contract,
    list_registered_assets,
    list_stage2_assets,
    verify_all_assets_ready,
)

__all__ = [
    "ContinuousCorridorMotionAsset",
    "DeterministicExogenousTraceAsset",
    "GazeboExecutionAdapterAsset",
    "NativePhysicalCoreAsset",
    "PLATFORM_ASSET_REGISTRY",
    "PlatformAssetSpec",
    "RAWSimOLiveConsoleAsset",
    "RAWSimONativeBackendAsset",
    "STAGE2_ASSET_REGISTRY",
    "SequentialRLCoordinatorAsset",
    "SymRawsimoClosedLoopAsset",
    "TimeVaryingSafeIntervalPlannerAsset",
    "TrackBCrossFidelityAsset",
    "get_asset_contract",
    "list_registered_assets",
    "list_stage2_assets",
    "verify_all_assets_ready",
]
