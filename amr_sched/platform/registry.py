"""Registry lookup and dependency readiness checks for `amr_sched.platform`."""

from __future__ import annotations

import pathlib
from typing import Any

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
from experiments.cpsa_scientific_attribution.foundation_manifest import verify_manifest_unchanged

ROOT = pathlib.Path(__file__).resolve().parents[2]

PLATFORM_ASSET_REGISTRY: dict[str, PlatformAssetSpec] = {
    NativePhysicalCoreAsset.SPEC.asset_id: NativePhysicalCoreAsset.SPEC,
    TimeVaryingSafeIntervalPlannerAsset.SPEC.asset_id: TimeVaryingSafeIntervalPlannerAsset.SPEC,
    DeterministicExogenousTraceAsset.SPEC.asset_id: DeterministicExogenousTraceAsset.SPEC,
    GazeboExecutionAdapterAsset.SPEC.asset_id: GazeboExecutionAdapterAsset.SPEC,
    RAWSimOLiveConsoleAsset.SPEC.asset_id: RAWSimOLiveConsoleAsset.SPEC,
    RAWSimONativeBackendAsset.SPEC.asset_id: RAWSimONativeBackendAsset.SPEC,
}

STAGE2_ASSET_REGISTRY: dict[str, PlatformAssetSpec] = {
    ContinuousCorridorMotionAsset.SPEC.asset_id: ContinuousCorridorMotionAsset.SPEC,
    SymRawsimoClosedLoopAsset.SPEC.asset_id: SymRawsimoClosedLoopAsset.SPEC,
    SequentialRLCoordinatorAsset.SPEC.asset_id: SequentialRLCoordinatorAsset.SPEC,
    TrackBCrossFidelityAsset.SPEC.asset_id: TrackBCrossFidelityAsset.SPEC,
}


def list_registered_assets() -> list[str]:
    return sorted(PLATFORM_ASSET_REGISTRY.keys())


def list_stage2_assets() -> list[str]:
    return sorted(STAGE2_ASSET_REGISTRY.keys())


def get_asset_contract(asset_id: str) -> PlatformAssetSpec:
    if asset_id in PLATFORM_ASSET_REGISTRY:
        return PLATFORM_ASSET_REGISTRY[asset_id]
    if asset_id in STAGE2_ASSET_REGISTRY:
        return STAGE2_ASSET_REGISTRY[asset_id]
    raise KeyError(f"Unregistered platform asset: {asset_id}")


def verify_all_assets_ready() -> dict[str, Any]:
    ok0, drifted = verify_manifest_unchanged()
    release_dirs = (ROOT / "crates" / "target" / "release", ROOT / "crates" / "adaptive_traffic_core" / "target" / "release")
    native_lib_exists = any(
        (rel_dir / name).exists()
        for rel_dir in release_dirs
        for name in ("adaptive_traffic_core.dll", "libadaptive_traffic_core.so", "libadaptive_traffic_core.dylib")
    )
    rawsimo_live_csproj = ROOT / "RAWSimO.Live" / "RAWSimO.Live.csproj"
    rawsimo_native_csproj = ROOT / "tools" / "rawsimo_native_backend" / "RAWSimONativeBackend.csproj"
    rawsimo_live_dll = ROOT / "RAWSimO.Live" / "bin" / "Release" / "net6.0" / "RAWSimO.Live.dll"
    rawsimo_native_dll = (
        ROOT / "tools" / "rawsimo_native_backend" / "bin" / "Release" / "net6.0" / "RAWSimONativeBackend.dll"
    )
    return {
        "task0_manifest_intact": bool(ok0),
        "task0_drifted": list(drifted),
        "dll_exists": native_lib_exists,
        "rawsimo_live_csproj_exists": rawsimo_live_csproj.exists(),
        "rawsimo_native_csproj_exists": rawsimo_native_csproj.exists(),
        "rawsimo_live_dll_exists": rawsimo_live_dll.exists(),
        "rawsimo_native_dll_exists": rawsimo_native_dll.exists(),
        "registered_count": len(PLATFORM_ASSET_REGISTRY),
        "asset_ids": list_registered_assets(),
        "stage2_registered_count": len(STAGE2_ASSET_REGISTRY),
        "stage2_asset_ids": list_stage2_assets(),
    }
