"""Formal Versioned Contracts for Shared `AMR-Scheduler` Research Platform Assets."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class PlatformAssetSpec:
    """Immutable metadata contract for a registered platform capability."""

    asset_id: str
    version: str
    owner_module: str
    dependencies: tuple[str, ...]
    safety_invariants: tuple[str, ...]
    regression_tests: tuple[str, ...]
    replaces_or_wraps: str


class NativePhysicalCoreAsset:
    """Versioned facade over Rust `RustWorldBridge` + `RustShieldProxy` + `atc_step_batch`."""

    SPEC = PlatformAssetSpec(
        asset_id="native_physical_core",
        version="1.1.0",
        owner_module="experiments.cpsa_adaptive_traffic.rust_engine",
        dependencies=("crates/adaptive_traffic_core/target/release/adaptive_traffic_core.dll",),
        safety_invariants=(
            "Zero-diff geometry wall_clearance (<1e-11 m vs Python MetricMap)",
            "Zero-diff LOS (0/500 mismatch vs Python)",
            "Exact M_sub=5 swept braking-invariant collision checking",
        ),
        regression_tests=("Tests/test_cpsa_adaptive_traffic.py", "Tests/test_ea_cpsipp_closure.py"),
        replaces_or_wraps="Wrapped cleanly atop MetricMap & BrakingInvariantShield without touching frozen files",
    )

    @staticmethod
    def attach_to_sim(sim: Any, *, hardened_proxy: bool = True, info_delay_s: float = 0.0) -> Any:
        from experiments.cpsa_adaptive_traffic.rust_engine import install_native_rust_physics

        return install_native_rust_physics(sim, hardened_proxy=hardened_proxy, info_delay_s=info_delay_s)


class TimeVaryingSafeIntervalPlannerAsset:
    """Versioned facade over Rust `RustAdaptiveContext` (`EA-CPSIPP`, `H3`, `H4`, `S0`)."""

    SPEC = PlatformAssetSpec(
        asset_id="time_varying_safe_interval_search",
        version="1.1.0",
        owner_module="crates/adaptive_traffic_core/src/time_varying_sipp.rs",
        dependencies=("crates/adaptive_traffic_core/target/release/adaptive_traffic_core.dll",),
        safety_invariants=(
            "Respects ReservationTable interval mutexes & physical edge capacities",
            "Supports exact_wait_dom vs explicit bounded-label anytime suboptimal search",
            "Strictly rejects blind holdout seeds 8001..8010",
        ),
        regression_tests=(
            "cargo test --manifest-path crates/adaptive_traffic_core/Cargo.toml",
            "Tests/test_ea_cpsipp_closure.py",
        ),
        replaces_or_wraps="Standalone sibling crate linking frozen spacetime_planner + reservation_core read-only",
    )

    @staticmethod
    def create_context(network: Any, *, max_speed: float = 0.85, dt: float = 1.0, slot_delta: int = 3, max_horizon: int = 400) -> Any:
        from experiments.cpsa_adaptive_traffic.rust_engine import RustAdaptiveContext

        return RustAdaptiveContext(network, max_speed=max_speed, dt=dt, slot_delta=slot_delta, max_horizon=max_horizon)


class DeterministicExogenousTraceAsset:
    """Versioned facade for worker-, hashseed-, and planner-invariant exogenous disturbances."""

    SPEC = PlatformAssetSpec(
        asset_id="deterministic_exogenous_trace",
        version="1.0.0",
        owner_module="experiments.cpsa_adaptive_traffic.reproducibility_and_safety",
        dependencies=("experiments/cpsa_scientific_attribution/foundation_manifest.py",),
        safety_invariants=(
            "CRC32 stable_str_seed (zero dependence on PYTHONHASHSEED)",
            "Decoupled task service durations & slowdowns independent of planner calls or worker count",
            "Rejects blind holdout seeds 8001..8010 via assert_adaptive_non_blind",
        ),
        regression_tests=("Tests/test_cpsa_adaptive_traffic.py", "Tests/test_ea_cpsipp_closure.py"),
        replaces_or_wraps="Extracts reproducible uncertainty streams atop UncertaintySpec",
    )

    @staticmethod
    def build_trace(scenario: str, spec: Any, seed: int, n_robots: int, n_tasks: int, horizon_s: float, disturb_slow_prob: float) -> Any:
        from experiments.cpsa_adaptive_traffic.reproducibility_and_safety import build_exogenous_trajectory

        return build_exogenous_trajectory(scenario, spec, seed, n_robots, n_tasks, horizon_s, disturb_slow_prob)


class GazeboExecutionAdapterAsset:
    """Versioned facade for WSL Gazebo 11 ODE closed-loop TCP/ROS2 physics verification."""

    SPEC = PlatformAssetSpec(
        asset_id="gazebo_execution_adapter",
        version="1.1.0",
        owner_module="experiments.ea_cpsipp_closure.gazebo_closed_loop_l3b",
        dependencies=("WSL2 Ubuntu Gazebo 11.10.2 (/usr/bin/gzserver)", "ROS2 Humble (/opt/ros/humble/bin/ros2)"),
        safety_invariants=(
            "Pure velocity actuation via SetLinearVel/SetAngularVel or /cmd_vel (SetWorldPose forbidden)",
            "Online bidirectional ODE feedback triggers live EA-CPSIPP/PartialCone/RL decisions",
            "Genuine ContactManager collision verification separate from SMART-ADG component checks",
        ),
        regression_tests=("Tests/test_ea_cpsipp_closure.py",),
        replaces_or_wraps="Bridges Gazebo 11 ODE + libamr_motion_guard.so with EA-CPSIPP closed-loop runtime",
    )


class RAWSimOLiveConsoleAsset:
    """Versioned contract for C# `RAWSimO.Live` / WPF (`8770` fleet + `9300` single-chassis) twin."""

    SPEC = PlatformAssetSpec(
        asset_id="rawsimo_live_console",
        version="1.1.0",
        owner_module="amr_sched.stream",
        dependencies=(
            "RAWSimO.Live/bin/Release/net6.0/RAWSimO.Live.dll",
            "RAWSimO.Visualization/bin/Release/net6.0-windows/RAWSimO.Visualization.dll",
            "interop/csharp/PoseMath.cs",
        ),
        safety_invariants=(
            "Strict SCHEMA_VERSION 1.0 backward compatibility with additive adaptive_telemetry",
            "ConsoleDoesNotPlanTests: WPF visualization never embeds AStarPlanner or MotionParameters",
            "Single-source PoseMath.cs shared between interop/csharp and RAWSimO.Live",
        ),
        regression_tests=(
            "Tests/test_fleet_stream_e2e.py",
            "Tests/test_protocol_authority.py",
            "Tests/RAWSimO.Live.Tests (297 xUnit tests)",
        ),
        replaces_or_wraps="Extends fleet stream 8770 & single-chassis 9300 cleanly with PDG/RL/Shield overlays",
    )


class RAWSimONativeBackendAsset:
    """Versioned contract for native `RAWSimO.Core` RMFS pod-picking backend + Rust planner plugin."""

    SPEC = PlatformAssetSpec(
        asset_id="rawsimo_native_backend",
        version="1.0.0",
        owner_module="experiments.ea_cpsipp_closure.rawsimo_native_backend",
        dependencies=(
            "tools/rawsimo_native_backend/bin/Release/net6.0/RAWSimONativeBackend.dll",
            "crates/adaptive_traffic_core/target/release/adaptive_traffic_core.dll",
        ),
        safety_invariants=(
            "Preserves RAWSimO.Core ReservationTable & BotNormal next-waypoint interlocking",
            "Dynamic IsLocked and pod IsObstacle separation (tunneling vs loaded bots)",
            "Colinear zero-wait straightaway coalescing validated via Graph.getIntermediateNodes",
        ),
        regression_tests=(
            "Tests/RAWSimO.Core.Tests (17 xUnit tests including GoldenFiles)",
            "Tests/test_ea_cpsipp_closure.py",
        ),
        replaces_or_wraps="Plugs Rust EA-CPSIPP / Orig_SIPP into RAWSimO.Core PathManager.PathFinder alongside Dummy/FAR/WHCAv/PAS/CBS",
    )


class ContinuousCorridorMotionAsset:
    """Versioned Stage 2 contract for continuous free-space & structured AMR motion (`M0–M6`)."""

    SPEC = PlatformAssetSpec(
        asset_id="continuous_corridor_motion",
        version="2.0.0",
        owner_module="experiments.stage2_coordination.motion_controllers",
        dependencies=("crates/adaptive_traffic_core/target/release/adaptive_traffic_core.dll",),
        safety_invariants=(
            "Exact M_sub=5 swept two-disc collision checks via Rust/Python BrakingInvariantShield",
            "Spatiotemporal Safe Corridor (SSC) lateral & longitudinal kinematic feasibility clamping",
            "Unified (M0_SpinTurn, M1_CurvPurePursuit, M2_ContinuousDWA, M3_MPPI, M4_RAMP, M5_RL, M6_ResCoupled)",
        ),
        regression_tests=("Tests/test_stage2_coordination.py",),
        replaces_or_wraps="Separates low-level kinematic motion choice cleanly from global graph planner",
    )


class SymRawsimoClosedLoopAsset:
    """Versioned Stage 2 contract for symmetric RAWSimO.Core IPathFinder closed-loop feedback."""

    SPEC = PlatformAssetSpec(
        asset_id="rawsimo_symmetric_closed_loop",
        version="2.0.0",
        owner_module="experiments.stage2_coordination.wp1_rawsimo_closed_loop",
        dependencies=(
            "tools/rawsimo_native_backend/bin/Release/net6.0/RAWSimONativeBackend.dll",
            "RAWSimO.Core/Control/PathManager.cs",
        ),
        safety_invariants=(
            "Symmetric IPathFinder callbacks (HopStarted, WaypointReached, ReservationFailed, StationaryOccupants)",
            "Coalesced collinear straightaway Physics.getTimeNeededToMove checkpoints & exact ReadyTime",
            "True 1-action wait step [(sn, wait_s)] eliminating premature BotMove reservation failures",
        ),
        regression_tests=(
            "Tests/RAWSimO.Core.Tests (17 xUnit tests)",
            "Tests/RAWSimO.Live.Tests (297 xUnit tests)",
            "Tests/test_stage2_coordination.py",
        ),
        replaces_or_wraps="Fixes all 6 Stage 1 RAWSimO C#/Python sync bugs with 0 FAR-exclusive shortcuts",
    )


class SequentialRLCoordinatorAsset:
    """Versioned Stage 2 contract for multi-seed GPU PyTorch RL (`K_legal > 1`, post-shield aligned)."""

    SPEC = PlatformAssetSpec(
        asset_id="sequential_rl_coordinator",
        version="2.0.0",
        owner_module="experiments.stage2_coordination.wp3_learning_coordination",
        dependencies=("amr_sched/rl/cuda_backend.py",),
        safety_invariants=(
            "Strict K_legal > 1 query gating (never delegates K_legal == 1 decisions)",
            "100% Post-Shield transition reward & execution alignment (0 pre/post mismatch)",
            "Strict train (6001..6004) / dev (6401..6403) / blind (9001..9010) seed separation",
        ),
        regression_tests=("Tests/test_stage2_coordination.py",),
        replaces_or_wraps="Cleanly replaces historical single-seed pre-shield RL wrappers",
    )


class TrackBCrossFidelityAsset:
    """Versioned Stage 2 contract for Track B cross-fidelity evaluation (`T0 -> T4`, 0 weight mutation)."""

    SPEC = PlatformAssetSpec(
        asset_id="track_b_cross_fidelity",
        version="2.0.0",
        owner_module="experiments.stage2_coordination.wp4_track_b_cross_fidelity",
        dependencies=("amr_sched/cvcr/physical_bridge.py",),
        safety_invariants=(
            "Zero weight mutation across all frozen Track B checkpoints verified via SHA-256",
            "Exact preservation of OperationSnapshot crews, tools, precedence, and cargo custody",
            "Supports T0 discrete through T4 closed-loop swept continuous BrakingInvariantShield execution",
        ),
        regression_tests=("Tests/test_stage2_coordination.py",),
        replaces_or_wraps="Bridges Track B production kitting policies cleanly onto continuous swept traffic",
    )


