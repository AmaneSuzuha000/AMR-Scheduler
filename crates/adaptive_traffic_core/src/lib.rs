//! `adaptive_traffic_core`: Native Rust EA-CPSIPP Planner + Swept Braking-Invariant Physical Engine.

pub mod ffi;
pub mod phys_shield;
pub mod time_varying_sipp;

pub use phys_shield::{
    BoxObstacle, CShieldCircle, CShieldConfig, CShieldResult, CRobotState, CStepSummary,
    CorridorCapsule, RustWorldMap, shield_filter_unified, step_dynamics_and_swept_collisions,
};
pub use time_varying_sipp::{
    AdaptiveSippParams, AdaptiveSippResult, ExecDensityField, TimeVaryingCpsSippPlanner,
};
