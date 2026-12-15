//! C-ABI Foreign Function Interface for `adaptive_traffic_core`.
//!
//! Exposes a single self-contained native DLL covering:
//!   - `AdaptivePlannerCtx`: PlannerGraph + ReservationTable + SlotCongestionField
//!     + ExecDensityField + CpsAStar / OrigSIPP / TimeVarying EA-CPSIPP.
//!   - `RustWorldMap`: Spatial-hashed world boxes / corridor capsules + BrakingInvariantShield
//!     + SweptSafeProxy + Batch Unicycle Kinematics & M_sub=5 Swept Collisions.

use crate::phys_shield::{
    fail_closed_shield, shield_filter_heavy, shield_filter_heavy_v2, shield_filter_unified,
    step_dynamics_and_swept_collisions, ATC_WORLD_MAGIC, BoxObstacle, CRobotState, CShieldCircle,
    CShieldConfig, CShieldResult, CStepSummary, CorridorCapsule, RustWorldMap, MAX_SHIELD_OBSTACLES,
};
pub use crate::phys_shield::{CHeavyDynamicsParams, CHeavyDynamicsParamsV2};
use crate::time_varying_sipp::{
    AdaptiveSippParams, ExecDensityField, SearchScratch, TimeVaryingCpsSippPlanner,
};
use reservation_core::{Interval, ReservationTable};
use spacetime_planner::{
    CpsSearchParams, PlannerGraph, SippPlanner, SlotCongestionField, SlotFieldConfig,
    SpacetimeAStarPlanner,
};
use std::ffi::CStr;
use std::os::raw::c_char;

const MAX_WORLD_ELEMS: usize = 1_000_000;
const MAX_BATCH_ELEMS: usize = 1_000_000;
const MAX_PHYSICAL_VALUE: f64 = 1.0e9;

fn valid_physical_values(values: &[f64]) -> bool {
    values
        .iter()
        .all(|value| value.is_finite() && value.abs() <= MAX_PHYSICAL_VALUE)
}

macro_rules! ffi_guard {
    ($fallback:expr, $body:expr) => {
        match std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| $body)) {
            Ok(v) => v,
            Err(_) => $fallback,
        }
    };
}

unsafe fn c_to_str<'a>(ptr: *const c_char) -> Option<&'a str> {
    if ptr.is_null() {
        None
    } else {
        CStr::from_ptr(ptr).to_str().ok()
    }
}

struct AdaptivePlannerCtxInner {
    graph: PlannerGraph,
    res: ReservationTable,
    field: Option<SlotCongestionField>,
    exec_field: ExecDensityField,
    scratch: SearchScratch,
    last_anytime_cut: u8,
}

impl AdaptivePlannerCtxInner {
    fn new() -> Self {
        Self {
            graph: PlannerGraph::new(),
            res: ReservationTable::new(),
            field: None,
            exec_field: ExecDensityField::new(3),
            scratch: SearchScratch::new(),
            last_anytime_cut: 0,
        }
    }
}

const ATC_CTX_MAGIC: u64 = 0x4154_4343_5458_4D31;

pub struct AdaptivePlannerCtx {
    magic: u64,
    inner: std::sync::Mutex<Option<AdaptivePlannerCtxInner>>,
}

#[inline]
unsafe fn valid_ctx_ref<'a>(ptr: *const AdaptivePlannerCtx) -> Option<&'a AdaptivePlannerCtx> {
    if ptr.is_null() || !ptr.is_aligned() || (*ptr).magic != ATC_CTX_MAGIC {
        return None;
    }
    Some(&*ptr)
}

#[inline]
unsafe fn valid_world_ref<'a>(ptr: *const RustWorldMap) -> Option<&'a RustWorldMap> {
    if ptr.is_null() || !ptr.is_aligned() || (*ptr).magic != ATC_WORLD_MAGIC {
        return None;
    }
    Some(&*ptr)
}

// Hold the lock for the entire mutation. Unwinding drops the detached state and
// poisons the mutex with its validity latch still empty.
struct ContextMutation<'a> {
    guard: std::sync::MutexGuard<'a, Option<AdaptivePlannerCtxInner>>,
    state: Option<AdaptivePlannerCtxInner>,
}

impl std::ops::Deref for ContextMutation<'_> {
    type Target = AdaptivePlannerCtxInner;

    fn deref(&self) -> &Self::Target {
        self.state.as_ref().expect("live mutation state")
    }
}

impl std::ops::DerefMut for ContextMutation<'_> {
    fn deref_mut(&mut self) -> &mut Self::Target {
        self.state.as_mut().expect("live mutation state")
    }
}

impl Drop for ContextMutation<'_> {
    fn drop(&mut self) {
        if !std::thread::panicking() {
            *self.guard = self.state.take();
        }
    }
}

impl AdaptivePlannerCtx {
    fn mutate(&self) -> Option<ContextMutation<'_>> {
        let mut guard = self.inner.lock().ok()?;
        let state = guard.take()?;
        Some(ContextMutation {
            guard,
            state: Some(state),
        })
    }
}

#[no_mangle]
pub extern "C" fn atc_ctx_create() -> *mut AdaptivePlannerCtx {
    ffi_guard!(std::ptr::null_mut(), {
        Box::into_raw(Box::new(AdaptivePlannerCtx {
            magic: ATC_CTX_MAGIC,
            inner: std::sync::Mutex::new(Some(AdaptivePlannerCtxInner::new())),
        }))
    })
}

/// # Safety
/// The context must be null or a live allocation with synchronized access.
#[no_mangle]
pub unsafe extern "C" fn atc_ctx_is_poisoned(ctx: *const AdaptivePlannerCtx) -> i32 {
    ffi_guard!(1, {
        let Some(ctx_ref) = valid_ctx_ref(ctx) else {
            return -1;
        };
        match ctx_ref.inner.lock() {
            Ok(guard) if guard.is_some() => 0,
            _ => 1,
        }
    })
}

/// # Safety
/// The context must be null or a live allocation with synchronized access.
#[no_mangle]
pub unsafe extern "C" fn atc_ctx_recover_reset(ctx: *mut AdaptivePlannerCtx) -> i32 {
    ffi_guard!(-1, {
        let Some(ctx_ref) = valid_ctx_ref(ctx) else {
            return -1;
        };
        let mut guard = ctx_ref.inner.lock().unwrap_or_else(|e| e.into_inner());
        *guard = Some(AdaptivePlannerCtxInner::new());
        ctx_ref.inner.clear_poison();
        0
    })
}

/// # Safety
/// Pointer arguments must be null or point to valid, correctly sized ABI values for this call.
#[no_mangle]
pub unsafe extern "C" fn atc_ctx_destroy(ctx: *mut AdaptivePlannerCtx) {
    ffi_guard!((), {
        if ctx.is_null() || !ctx.is_aligned() || (*ctx).magic != ATC_CTX_MAGIC {
            return;
        }
        (*ctx).magic = 0;
        drop(Box::from_raw(ctx));
    });
}

/// # Safety
/// Pointer arguments must be null or point to valid, correctly sized ABI values for this call.
#[no_mangle]
pub unsafe extern "C" fn atc_ctx_set_dt(ctx: *mut AdaptivePlannerCtx, dt_s: f64) {
    ffi_guard!((), {
        if let Some(ctx_ref) = valid_ctx_ref(ctx) {
            if !dt_s.is_finite() || dt_s <= 0.0 {
                return;
            }
            let Some(mut c) = ctx_ref.mutate() else {
                return;
            };
            c.graph.set_dt_s(dt_s);
        }
    });
}

/// # Safety
/// Pointer arguments must be null or point to valid, correctly sized ABI values for this call.
#[no_mangle]
pub unsafe extern "C" fn atc_ctx_add_node(
    ctx: *mut AdaptivePlannerCtx,
    name: *const c_char,
    capacity: usize,
    x: f64,
    y: f64,
) -> u16 {
    ffi_guard!(u16::MAX, {
        let Some(ctx_ref) = valid_ctx_ref(ctx) else {
            return u16::MAX;
        };
        let Some(mut c) = ctx_ref.mutate() else {
            return u16::MAX;
        };
        let Some(s) = c_to_str(name) else {
            return u16::MAX;
        };
        let idx = c.graph.set_node_capacity(s, capacity);
        c.graph.set_node_coords_indexed(idx, x, y);
        idx
    })
}

/// # Safety
/// Pointer arguments must be null or point to valid, correctly sized ABI values for this call.
#[no_mangle]
pub unsafe extern "C" fn atc_ctx_add_edge(
    ctx: *mut AdaptivePlannerCtx,
    src: *const c_char,
    dst: *const c_char,
    steps: u32,
    time_s: f64,
    cap: usize,
    phys_cap: usize,
) -> bool {
    ffi_guard!(false, {
        let Some(ctx_ref) = valid_ctx_ref(ctx) else {
            return false;
        };
        let Some(mut c) = ctx_ref.mutate() else {
            return false;
        };
        if steps == 0 || !time_s.is_finite() || time_s < 0.0 {
            return false;
        }
        let (Some(u), Some(v)) = (c_to_str(src), c_to_str(dst)) else {
            return false;
        };
        c.graph
            .add_edge_with_time(u, v, steps, time_s, cap, phys_cap);
        true
    })
}

/// # Safety
/// Pointer arguments must be null or point to valid, correctly sized ABI values for this call.
#[no_mangle]
pub unsafe extern "C" fn atc_ctx_init_field(
    ctx: *mut AdaptivePlannerCtx,
    l_rad: u32,
    t_rad: u32,
    sigma_l: f64,
    sigma_t: f64,
    ks: u32,
    kt: u32,
    slot_delta: u32,
    max_horizon: i32,
    t_start: i32,
) {
    ffi_guard!((), {
        if let Some(ctx_ref) = valid_ctx_ref(ctx) {
            let Some(mut c) = ctx_ref.mutate() else {
                return;
            };
            c.field = Some(SlotCongestionField::new(
                &c.graph,
                SlotFieldConfig {
                    spatial_radius_l: l_rad,
                    temporal_radius_t: t_rad,
                    sigma_l,
                    sigma_t,
                    lookahead_ks: ks,
                    lookahead_kt: kt,
                    slot_delta: slot_delta.max(1),
                    max_track_horizon: max_horizon,
                    t_start,
                },
            ));
            c.exec_field = ExecDensityField::new(slot_delta.max(1) as i32);
        }
    });
}

/// # Safety
/// Pointer arguments must be null or point to valid, correctly sized ABI values for this call.
#[no_mangle]
pub unsafe extern "C" fn atc_ctx_res_clear(ctx: *mut AdaptivePlannerCtx) {
    ffi_guard!((), {
        if let Some(ctx_ref) = valid_ctx_ref(ctx) {
            let Some(mut c) = ctx_ref.mutate() else {
                return;
            };
            c.res.clear();
            if let Some(ref mut fld) = c.field {
                fld.clear();
            }
            c.exec_field.clear();
        }
    });
}

/// # Safety
/// Pointer arguments must be null or point to valid, correctly sized ABI values for this call.
#[no_mangle]
pub unsafe extern "C" fn atc_ctx_res_purge_before(ctx: *mut AdaptivePlannerCtx, step: i64) {
    ffi_guard!((), {
        if let Some(ctx_ref) = valid_ctx_ref(ctx) {
            let Some(mut c) = ctx_ref.mutate() else {
                return;
            };
            c.res.purge_before(step);
        }
    });
}

/// # Safety
/// Pointer arguments must be null or point to valid, correctly sized ABI values for this call.
#[no_mangle]
pub unsafe extern "C" fn atc_ctx_res_release_agv(
    ctx: *mut AdaptivePlannerCtx,
    agv_id: *const c_char,
) {
    ffi_guard!((), {
        let Some(ctx_ref) = valid_ctx_ref(ctx) else {
            return;
        };
        let Some(mut c) = ctx_ref.mutate() else {
            return;
        };
        let Some(agv) = c_to_str(agv_id) else {
            return;
        };
        c.res.release_all(agv);
        if let Some(ref mut fld) = c.field {
            fld.remove_agv(agv);
        }
    });
}

/// # Safety
/// Pointer arguments must be null or point to valid, correctly sized ABI values for this call.
#[no_mangle]
pub unsafe extern "C" fn atc_ctx_res_reserve_node(
    ctx: *mut AdaptivePlannerCtx,
    node_idx: u16,
    start: i64,
    end: i64,
    agv_id: *const c_char,
) -> bool {
    ffi_guard!(false, {
        let Some(ctx_ref) = valid_ctx_ref(ctx) else {
            return false;
        };
        let Some(mut c) = ctx_ref.mutate() else {
            return false;
        };
        let Some(agv) = c_to_str(agv_id) else {
            return false;
        };
        let Some(name) = c.graph.node_name(node_idx).map(str::to_owned) else {
            return false;
        };
        if let Ok(iv) = Interval::try_new(start, end) {
            c.res.reserve_node(name, iv, agv);
            return true;
        }
        false
    })
}

/// # Safety
/// Pointer arguments must be null or point to valid, correctly sized ABI values for this call.
#[no_mangle]
pub unsafe extern "C" fn atc_ctx_res_reserve_edge(
    ctx: *mut AdaptivePlannerCtx,
    u_idx: u16,
    v_idx: u16,
    start: i64,
    end: i64,
    agv_id: *const c_char,
) -> bool {
    ffi_guard!(false, {
        let Some(ctx_ref) = valid_ctx_ref(ctx) else {
            return false;
        };
        let Some(mut c) = ctx_ref.mutate() else {
            return false;
        };
        let Some(agv) = c_to_str(agv_id) else {
            return false;
        };
        let (Some(u_n), Some(v_n)) = (
            c.graph.node_name(u_idx).map(str::to_owned),
            c.graph.node_name(v_idx).map(str::to_owned),
        ) else {
            return false;
        };
        if let Ok(iv) = Interval::try_new(start, end) {
            c.res.reserve_edge(u_n, v_n, iv, agv);
            return true;
        }
        false
    })
}

/// # Safety
/// Pointer arguments must be null or point to valid, correctly sized ABI values for this call.
#[no_mangle]
pub unsafe extern "C" fn atc_ctx_field_add_points(
    ctx: *mut AdaptivePlannerCtx,
    agv_id: *const c_char,
    node_idxs: *const u16,
    steps: *const i32,
    count: usize,
    horizon: i32,
) {
    ffi_guard!((), {
        if count == 0 || node_idxs.is_null() || steps.is_null() {
            return;
        }
        let Some(ctx_ref) = valid_ctx_ref(ctx) else {
            return;
        };
        let Some(mut c) = ctx_ref.mutate() else {
            return;
        };
        let Some(agv) = c_to_str(agv_id) else {
            return;
        };
        let Some(ref mut fld) = c.field else {
            return;
        };
        let ns = std::slice::from_raw_parts(node_idxs, count);
        let ss = std::slice::from_raw_parts(steps, count);
        fld.add_agv_transitions(agv, ns, ss, if horizon >= 0 { Some(horizon) } else { None });
    });
}

/// Returns positive infinity when the context is invalid or poisoned.
/// # Safety
/// Pointer arguments must be null or point to valid, correctly sized ABI values for this call.
#[no_mangle]
pub unsafe extern "C" fn atc_ctx_field_slot_phi(
    ctx: *const AdaptivePlannerCtx,
    node_idx: u16,
    step: i32,
) -> f64 {
    ffi_guard!(f64::INFINITY, {
        let Some(ctx_ref) = valid_ctx_ref(ctx) else {
            return f64::INFINITY;
        };
        let Ok(c) = ctx_ref.inner.lock() else {
            return f64::INFINITY;
        };
        let Some(c) = c.as_ref() else {
            return f64::INFINITY;
        };
        let Some(ref fld) = c.field else {
            return 0.0;
        };
        fld.slot_phi_read(node_idx, step)
    })
}

/// # Safety
/// Pointer arguments must be null or point to valid, correctly sized ABI values for this call.
#[no_mangle]
pub unsafe extern "C" fn atc_ctx_exec_decay(ctx: *mut AdaptivePlannerCtx, factor: f64) {
    ffi_guard!((), {
        if let Some(ctx_ref) = valid_ctx_ref(ctx) {
            if !factor.is_finite() || !(0.0..=1.0).contains(&factor) {
                return;
            }
            let Some(mut c) = ctx_ref.mutate() else {
                return;
            };
            c.exec_field.decay(factor);
        }
    });
}

/// # Safety
/// Pointer arguments must be null or point to valid, correctly sized ABI values for this call.
#[no_mangle]
pub unsafe extern "C" fn atc_ctx_exec_add(
    ctx: *mut AdaptivePlannerCtx,
    node_idx: u16,
    step: i32,
    delta: f64,
    horizon_slots: i32,
) {
    ffi_guard!((), {
        if let Some(ctx_ref) = valid_ctx_ref(ctx) {
            if !delta.is_finite() || delta < 0.0 {
                return;
            }
            let Some(mut c) = ctx_ref.mutate() else {
                return;
            };
            c.exec_field
                .add_density(node_idx, step, delta, horizon_slots.clamp(0, 64));
        }
    });
}

/// # Safety
/// Pointer arguments must be null or point to valid, correctly sized ABI values for this call.
#[no_mangle]
pub unsafe extern "C" fn atc_ctx_set_traffic_indexed(
    ctx: *mut AdaptivePlannerCtx,
    u_idxs: *const u16,
    v_idxs: *const u16,
    w_q3: *const u32,
    count: usize,
    cutoff_step: u32,
) {
    ffi_guard!((), {
        let Some(ctx_ref) = valid_ctx_ref(ctx) else {
            return;
        };
        let Some(mut c) = ctx_ref.mutate() else {
            return;
        };
        c.graph.clear_traffic_penalties();
        c.graph.set_traffic_cutoff(cutoff_step);
        if count == 0 || u_idxs.is_null() || v_idxs.is_null() || w_q3.is_null() {
            return;
        }
        let us = std::slice::from_raw_parts(u_idxs, count);
        let vs = std::slice::from_raw_parts(v_idxs, count);
        let ws = std::slice::from_raw_parts(w_q3, count);
        for i in 0..count {
            c.graph
                .set_edge_traffic_penalty_indexed(us[i], vs[i], ws[i]);
        }
    });
}

/// Returns u8::MAX when the context is invalid or poisoned.
/// # Safety
/// Pointer arguments must be null or point to valid, correctly sized ABI values for this call.
#[no_mangle]
pub unsafe extern "C" fn atc_ctx_last_anytime_cut(ctx: *const AdaptivePlannerCtx) -> u8 {
    ffi_guard!(u8::MAX, {
        let Some(ctx_ref) = valid_ctx_ref(ctx) else {
            return u8::MAX;
        };
        let Ok(c) = ctx_ref.inner.lock() else {
            return u8::MAX;
        };
        let Some(c) = c.as_ref() else {
            return u8::MAX;
        };
        c.last_anytime_cut
    })
}

/// # Safety
/// Pointer arguments must be null or point to valid, correctly sized ABI values for this call.
#[no_mangle]
pub unsafe extern "C" fn atc_ctx_plan(
    ctx: *mut AdaptivePlannerCtx,
    mode: i32, // 0 = CPS-A*, 1 = OrigSIPP, 2 = EA-CPSIPP
    start_idx: u16,
    goal_idx: u16,
    start_step: u32,
    agv_id: *const c_char,
    horizon: u32,
    alpha: f64,
    beta: f64,
    gamma_cps: f64,
    gamma_exec: f64,
    time_varying: u8,
    use_exec: u8,
    multi_dep_k: usize,
    pareto_labels: usize,
    bottleneck_boost: f64,
    goal_park_steps: u32,
    goal_park_until: i64,
    max_expansions: usize,
    exact_wait_dom: u8,
    event_driven_dep: u8,
    adaptive_k: u8,
    deadline_us: u64,
    out_nodes: *mut u16,
    out_arrivals: *mut u32,
    max_len: usize,
    out_wait_steps: *mut u32,
    out_expansions: *mut usize,
) -> i32 {
    ffi_guard!(-1, {
        if horizon > i32::MAX as u32 {
            return -1;
        }
        let Some(ctx_ref) = valid_ctx_ref(ctx) else {
            return -1;
        };
        let Some(mut c) = ctx_ref.mutate() else {
            return -1;
        };
        let Some(agv) = c_to_str(agv_id) else {
            return -1;
        };
        c.last_anytime_cut = 0;
        let AdaptivePlannerCtxInner {
            graph,
            res,
            field,
            exec_field,
            scratch,
            ..
        } = &mut *c;
        let gpu = if goal_park_until >= 0 {
            match u32::try_from(goal_park_until) {
                Ok(v) => Some(v),
                Err(_) => return -1,
            }
        } else {
            None
        };
        let (nodes, arrivals, wait_steps, expansions, found) = if mode == 0 {
            let sp = SpacetimeAStarPlanner::new(max_expansions);
            let res = sp.plan_cps_indexed(
                &*graph,
                &*res,
                field.as_mut(),
                start_idx,
                goal_idx,
                start_step,
                agv,
                horizon,
                CpsSearchParams {
                    mode_oneshot: false,
                    alpha,
                    beta,
                    gamma: gamma_cps,
                    lookahead_omega: 0.0,
                    goal_park_until: gpu,
                    goal_park_steps,
                    prev_arrival_node: u16::MAX,
                    max_expansions_override: max_expansions,
                    collect_blockers: false,
                },
            );
            match res.path {
                Some(p) => (p.nodes, p.arrivals, p.wait_steps, res.expansions, true),
                None => (Vec::new(), Vec::new(), 0, res.expansions, false),
            }
        } else if mode == 1 {
            let sp = SippPlanner::new(max_expansions);
            let res = sp.plan_indexed_ex(
                &*graph,
                &*res,
                field.as_ref(),
                start_idx,
                goal_idx,
                start_step,
                agv,
                horizon,
                CpsSearchParams {
                    mode_oneshot: false,
                    alpha,
                    beta,
                    gamma: gamma_cps,
                    lookahead_omega: 0.0,
                    goal_park_until: gpu,
                    goal_park_steps,
                    prev_arrival_node: u16::MAX,
                    max_expansions_override: max_expansions,
                    collect_blockers: false,
                },
            );
            match res.path {
                Some(p) => (p.nodes, p.arrivals, p.wait_steps, res.expansions, true),
                None => (Vec::new(), Vec::new(), 0, res.expansions, false),
            }
        } else {
            let sp = TimeVaryingCpsSippPlanner::new(max_expansions);
            let res = sp.plan_with_scratch(
                scratch,
                &*graph,
                &*res,
                field.as_mut(),
                Some(&*exec_field),
                start_idx,
                goal_idx,
                start_step,
                agv,
                horizon,
                AdaptiveSippParams {
                    alpha,
                    beta,
                    gamma_cps,
                    gamma_exec,
                    time_varying_cps: time_varying != 0,
                    use_exec_field: use_exec != 0,
                    multi_departure_k: multi_dep_k,
                    pareto_labels,
                    bottleneck_boost,
                    goal_park_steps,
                    goal_park_until: gpu,
                    max_expansions,
                    exact_wait_dom: exact_wait_dom != 0,
                    event_driven_dep: event_driven_dep != 0,
                    adaptive_k: adaptive_k != 0,
                    deadline_us,
                },
            );
            c.last_anytime_cut = if res.anytime_cut { 1 } else { 0 };
            (
                res.nodes,
                res.arrivals,
                res.wait_steps,
                res.expansions,
                res.found,
            )
        };

        if !out_expansions.is_null() {
            *out_expansions = expansions;
        }
        if !out_wait_steps.is_null() {
            *out_wait_steps = wait_steps;
        }
        if !found {
            return -1;
        }
        let n = nodes.len();
        if n == 0 {
            return 0;
        }
        if out_nodes.is_null() || out_arrivals.is_null() || n > max_len {
            return -2;
        }
        std::ptr::copy_nonoverlapping(nodes.as_ptr(), out_nodes, n);
        std::ptr::copy_nonoverlapping(arrivals.as_ptr(), out_arrivals, n);
        n as i32
    })
}

// =========================================================================
// Native World Map, Swept Shield, and Batch Kinematics / Collision FFI
// =========================================================================

/// # Safety
/// Pointer arguments must be null or point to valid, correctly sized ABI values for this call.
#[no_mangle]
pub unsafe extern "C" fn atc_world_create(
    has_bounds: u8,
    x_min: f64,
    y_min: f64,
    x_max: f64,
    y_max: f64,
    cell_size: f64,
    boxes_flat: *const f64,
    n_boxes: usize,
    caps_flat: *const f64,
    n_caps: usize,
) -> *mut RustWorldMap {
    ffi_guard!(std::ptr::null_mut(), {
        if !valid_physical_values(&[x_min, y_min, x_max, y_max, cell_size])
            || cell_size <= 0.0
            || (has_bounds != 0 && (x_min >= x_max || y_min >= y_max))
            || n_boxes > MAX_WORLD_ELEMS
            || n_caps > MAX_WORLD_ELEMS
        {
            return std::ptr::null_mut();
        }
        let mut boxes = Vec::with_capacity(n_boxes);
        if n_boxes > 0 {
            if boxes_flat.is_null() {
                return std::ptr::null_mut();
            }
            let Some(total) = n_boxes.checked_mul(4) else {
                return std::ptr::null_mut();
            };
            let sl = std::slice::from_raw_parts(boxes_flat, total);
            if !valid_physical_values(sl) {
                return std::ptr::null_mut();
            }
            for i in 0..n_boxes {
                let obstacle = BoxObstacle {
                    x_min: sl[i * 4],
                    y_min: sl[i * 4 + 1],
                    x_max: sl[i * 4 + 2],
                    y_max: sl[i * 4 + 3],
                };
                if obstacle.x_min > obstacle.x_max || obstacle.y_min > obstacle.y_max {
                    return std::ptr::null_mut();
                }
                boxes.push(obstacle);
            }
        }
        let mut caps = Vec::with_capacity(n_caps);
        if n_caps > 0 {
            if caps_flat.is_null() {
                return std::ptr::null_mut();
            }
            let Some(total) = n_caps.checked_mul(5) else {
                return std::ptr::null_mut();
            };
            let sl = std::slice::from_raw_parts(caps_flat, total);
            if !valid_physical_values(sl) {
                return std::ptr::null_mut();
            }
            for i in 0..n_caps {
                let capsule = CorridorCapsule {
                    ax: sl[i * 5],
                    ay: sl[i * 5 + 1],
                    bx: sl[i * 5 + 2],
                    by: sl[i * 5 + 3],
                    half_width_m: sl[i * 5 + 4],
                };
                if capsule.half_width_m < 0.0 {
                    return std::ptr::null_mut();
                }
                caps.push(capsule);
            }
        }
        let mut world = RustWorldMap::new(
            has_bounds != 0,
            x_min,
            y_min,
            x_max,
            y_max,
            cell_size,
            boxes,
            caps,
        );
        world.magic = ATC_WORLD_MAGIC;
        Box::into_raw(Box::new(world))
    })
}

/// # Safety
/// Pointer arguments must be null or point to valid, correctly sized ABI values for this call.
#[no_mangle]
pub unsafe extern "C" fn atc_world_destroy(world: *mut RustWorldMap) {
    ffi_guard!((), {
        if world.is_null() || !world.is_aligned() || (*world).magic != ATC_WORLD_MAGIC {
            return;
        }
        (*world).magic = 0;
        drop(Box::from_raw(world));
    });
}

/// # Safety
/// Pointer arguments must be null or point to valid, correctly sized ABI values for this call.
#[no_mangle]
pub unsafe extern "C" fn atc_world_wall_clearance(
    world: *const RustWorldMap,
    x: f64,
    y: f64,
    theta: f64,
    radius: f64,
    half_off: f64,
    is_capsule: u8,
) -> f64 {
    ffi_guard!(-1e9, {
        if !valid_physical_values(&[x, y, theta, radius, half_off])
            || radius < 0.0
            || half_off < 0.0
        {
            return -1e9;
        }
        let Some(w) = valid_world_ref(world) else {
            return -1e9;
        };
        w.wall_clearance(x, y, theta, radius, half_off, is_capsule != 0)
    })
}

/// # Safety
/// Pointer arguments must be null or point to valid, correctly sized ABI values for this call.
#[no_mangle]
pub unsafe extern "C" fn atc_world_has_los(
    world: *const RustWorldMap,
    ax: f64,
    ay: f64,
    bx: f64,
    by: f64,
) -> u8 {
    ffi_guard!(0, {
        if !valid_physical_values(&[ax, ay, bx, by]) {
            return 0;
        }
        let Some(w) = valid_world_ref(world) else {
            return 0;
        };
        if w.has_line_of_sight(ax, ay, bx, by) {
            1
        } else {
            0
        }
    })
}

/// # Safety
/// Pointer arguments must be null or point to valid, correctly sized ABI values for this call.
#[no_mangle]
pub unsafe extern "C" fn atc_shield_filter(
    world: *const RustWorldMap,
    cfg: *const CShieldConfig,
    x: f64,
    y: f64,
    theta: f64,
    v: f64,
    omega: f64,
    v_cmd: f64,
    omega_cmd: f64,
    obs: *const CShieldCircle,
    n_obs: usize,
    center_w: f64,
    has_ref_wp: u8,
    wx: f64,
    wy: f64,
    obs_pos_std: f64,
    obs_vel_std: f64,
    speed_factor: f64,
    info_delay_s: f64,
    hardened_proxy: u8,
    out_res: *mut CShieldResult,
) -> bool {
    ffi_guard!(false, {
        shield_filter_ffi(
            world,
            cfg,
            x,
            y,
            theta,
            v,
            omega,
            v_cmd,
            omega_cmd,
            obs,
            n_obs,
            center_w,
            has_ref_wp,
            wx,
            wy,
            obs_pos_std,
            obs_vel_std,
            speed_factor,
            info_delay_s,
            hardened_proxy,
            out_res,
            None,
        )
    })
}

/// V1 heavy-load extension. A null heavy pointer follows the legacy exact path.
/// # Safety
/// Pointer arguments must be null or point to valid, correctly sized ABI values for this call.
#[no_mangle]
pub unsafe extern "C" fn atc_shield_filter_heavy(
    world: *const RustWorldMap,
    cfg: *const CShieldConfig,
    x: f64,
    y: f64,
    theta: f64,
    v: f64,
    omega: f64,
    v_cmd: f64,
    omega_cmd: f64,
    obs: *const CShieldCircle,
    n_obs: usize,
    center_w: f64,
    has_ref_wp: u8,
    wx: f64,
    wy: f64,
    obs_pos_std: f64,
    obs_vel_std: f64,
    speed_factor: f64,
    info_delay_s: f64,
    hardened_proxy: u8,
    out_res: *mut CShieldResult,
    heavy_params: *const CHeavyDynamicsParams,
) -> bool {
    ffi_guard!(false, {
        shield_filter_ffi(
            world,
            cfg,
            x,
            y,
            theta,
            v,
            omega,
            v_cmd,
            omega_cmd,
            obs,
            n_obs,
            center_w,
            has_ref_wp,
            wx,
            wy,
            obs_pos_std,
            obs_vel_std,
            speed_factor,
            info_delay_s,
            hardened_proxy,
            out_res,
            heavy_params.as_ref(),
        )
    })
}

/// # Safety
/// Pointer arguments must be null or valid, aligned ABI values for this call.
/// The obstacle array must contain n_obs readable entries.
#[no_mangle]
pub unsafe extern "C" fn atc_shield_filter_heavy_v2(
    world: *const RustWorldMap,
    cfg: *const CShieldConfig,
    x: f64,
    y: f64,
    theta: f64,
    v: f64,
    omega: f64,
    v_cmd: f64,
    omega_cmd: f64,
    obs: *const CShieldCircle,
    n_obs: usize,
    center_w: f64,
    has_ref_wp: u8,
    wx: f64,
    wy: f64,
    obs_pos_std: f64,
    obs_vel_std: f64,
    speed_factor: f64,
    info_delay_s: f64,
    hardened_proxy: u8,
    heavy_params: *const CHeavyDynamicsParamsV2,
) -> CShieldResult {
    ffi_guard!(fail_closed_shield(), {
        let Some(world_ref) = valid_world_ref(world) else {
            return fail_closed_shield();
        };
        if cfg.is_null()
            || !cfg.is_aligned()
            || heavy_params.is_null()
            || !heavy_params.is_aligned()
            || n_obs > MAX_SHIELD_OBSTACLES
            || (n_obs > 0 && (obs.is_null() || !obs.is_aligned()))
        {
            return fail_closed_shield();
        }
        let obstacles = if n_obs == 0 {
            &[]
        } else {
            std::slice::from_raw_parts(obs, n_obs)
        };
        shield_filter_heavy_v2(
            world_ref,
            &*cfg,
            x,
            y,
            theta,
            v,
            omega,
            v_cmd,
            omega_cmd,
            obstacles,
            center_w,
            has_ref_wp != 0,
            wx,
            wy,
            obs_pos_std,
            obs_vel_std,
            speed_factor,
            info_delay_s,
            hardened_proxy != 0,
            &*heavy_params,
        )
    })
}

#[allow(clippy::too_many_arguments)]
unsafe fn shield_filter_ffi(
    world: *const RustWorldMap,
    cfg: *const CShieldConfig,
    x: f64,
    y: f64,
    theta: f64,
    v: f64,
    omega: f64,
    v_cmd: f64,
    omega_cmd: f64,
    obs: *const CShieldCircle,
    n_obs: usize,
    center_w: f64,
    has_ref_wp: u8,
    wx: f64,
    wy: f64,
    obs_pos_std: f64,
    obs_vel_std: f64,
    speed_factor: f64,
    info_delay_s: f64,
    hardened_proxy: u8,
    out_res: *mut CShieldResult,
    heavy: Option<&CHeavyDynamicsParams>,
) -> bool {
    ffi_guard!(false, {
        let (Some(w), Some(cf), Some(out)) = (valid_world_ref(world), cfg.as_ref(), out_res.as_mut())
        else {
            return false;
        };
        if heavy.is_some_and(|params| params.effective_deceleration().is_none()) {
            *out = fail_closed_shield();
            return false;
        }
        if n_obs > MAX_SHIELD_OBSTACLES || (n_obs > 0 && obs.is_null()) {
            *out = fail_closed_shield();
            return false;
        }
        let scalars = [
            x,
            y,
            theta,
            v,
            omega,
            v_cmd,
            omega_cmd,
            center_w,
            wx,
            wy,
            obs_pos_std,
            obs_vel_std,
            speed_factor,
            info_delay_s,
        ];
        let cfg_values = [
            cf.radius_m,
            cf.half_offset_m,
            cf.hard_min_clear_m,
            cf.wall_min_clear_m,
            cf.dt,
            cf.max_v,
            cf.max_omega,
            cf.max_dv_dt,
            cf.max_dw_dt,
            cf.min_substep_wall_m,
            cf.min_substep_obs_m,
        ];
        if cf.horizon_steps < 0
            || cf.dt <= 0.0
            || !valid_physical_values(&scalars)
            || !valid_physical_values(&cfg_values)
        {
            *out = fail_closed_shield();
            return false;
        }
        let obs_sl = if n_obs > 0 {
            std::slice::from_raw_parts(obs, n_obs)
        } else {
            &[]
        };
        if obs_sl
            .iter()
            .any(|o| !valid_physical_values(&[o.x, o.y, o.vx, o.vy, o.radius]) || o.radius < 0.0)
        {
            *out = fail_closed_shield();
            return false;
        }
        if let Some(params) = heavy {
            *out = shield_filter_heavy(
                w,
                cf,
                x,
                y,
                theta,
                v,
                omega,
                v_cmd,
                omega_cmd,
                obs_sl,
                center_w,
                has_ref_wp != 0,
                wx,
                wy,
                obs_pos_std,
                obs_vel_std,
                speed_factor,
                info_delay_s,
                hardened_proxy != 0,
                params,
            );
        } else {
            *out = shield_filter_unified(
                w,
                cf,
                x,
                y,
                theta,
                v,
                omega,
                v_cmd,
                omega_cmd,
                obs_sl,
                center_w,
                has_ref_wp != 0,
                wx,
                wy,
                obs_pos_std,
                obs_vel_std,
                speed_factor,
                info_delay_s,
                hardened_proxy != 0,
            );
        }
        true
    })
}

/// # Safety
/// Pointer arguments must be null or point to valid, correctly sized ABI values for this call.
#[no_mangle]
pub unsafe extern "C" fn atc_step_batch(
    world: *const RustWorldMap,
    robots: *mut CRobotState,
    n_robots: usize,
    intruders: *mut CShieldCircle,
    n_intr: usize,
    radius: f64,
    half_off: f64,
    is_capsule: u8,
    dt: f64,
    max_v: f64,
    max_omega: f64,
    max_dv_dt: f64,
    max_dw_dt: f64,
    substeps: usize,
    out_summary: *mut CStepSummary,
) -> bool {
    ffi_guard!(false, {
        if out_summary.is_null() || !out_summary.is_aligned() {
            return false;
        }
        let Some(out) = out_summary.as_mut() else {
            return false;
        };
        *out = CStepSummary {
            min_clear_m: -1.0,
            ..CStepSummary::default()
        };
        let Some(w) = valid_world_ref(world) else {
            return false;
        };
        if n_robots > MAX_BATCH_ELEMS
            || n_intr > MAX_BATCH_ELEMS
            || substeps == 0
            || substeps > 64
            || (n_robots > 0 && (robots.is_null() || !robots.is_aligned()))
            || (n_intr > 0 && (intruders.is_null() || !intruders.is_aligned()))
            || !valid_physical_values(&[
                radius, half_off, dt, max_v, max_omega, max_dv_dt, max_dw_dt,
            ])
            || radius < 0.0
            || half_off < 0.0
            || max_v < 0.0
            || max_omega < 0.0
            || max_dv_dt < 0.0
            || max_dw_dt < 0.0
            || dt <= 0.0
        {
            return false;
        }
        let r_sl = if n_robots > 0 {
            std::slice::from_raw_parts_mut(robots, n_robots)
        } else {
            &mut []
        };
        let i_sl = if n_intr > 0 {
            std::slice::from_raw_parts_mut(intruders, n_intr)
        } else {
            &mut []
        };
        if r_sl.iter().any(|robot| {
            !valid_physical_values(&[
                robot.x,
                robot.y,
                robot.theta,
                robot.v,
                robot.omega,
                robot.speed_factor,
                robot.service_rem_s,
                robot.cmd_v,
                robot.cmd_w,
            ]) || robot.speed_factor < 0.0
                || robot.service_rem_s < 0.0
        }) || i_sl.iter().any(|intruder| {
            !valid_physical_values(&[
                intruder.x,
                intruder.y,
                intruder.vx,
                intruder.vy,
                intruder.radius,
            ]) || intruder.radius < 0.0
        }) {
            return false;
        }
        *out = step_dynamics_and_swept_collisions(
            w,
            r_sl,
            i_sl,
            radius,
            half_off,
            is_capsule != 0,
            dt,
            max_v,
            max_omega,
            max_dv_dt,
            max_dw_dt,
            substeps,
        );
        true
    })
}

#[no_mangle]
pub extern "C" fn atc_ffi_unwind_probe() -> i32 {
    ffi_guard!(-1, {
        panic!("intentional_ffi_unwind_probe");
    })
}

#[cfg(test)]
mod adaptive_ctx_concurrency_tests {
    use super::*;
    use std::ffi::CString;

    #[test]
    fn shared_context_calls_are_mutex_serialized() {
        let raw = atc_ctx_create();
        assert!(!raw.is_null());
        let addr = raw as usize;
        std::thread::scope(|scope| {
            for thread_id in 0..4 {
                scope.spawn(move || {
                    let ctx = addr as *mut AdaptivePlannerCtx;
                    let node = CString::new(format!("n{thread_id}")).unwrap();
                    let agv = CString::new(format!("a{thread_id}")).unwrap();
                    for step in 0..100 {
                        unsafe {
                            atc_ctx_set_dt(ctx, 0.1);
                            let idx =
                                atc_ctx_add_node(ctx, node.as_ptr(), 1, thread_id as f64, 0.0);
                            assert_ne!(idx, u16::MAX);
                            atc_ctx_reserve_node_for_test(ctx, idx, step, agv.as_ptr());
                            atc_ctx_res_purge_before(ctx, step - 1);
                            let _ = atc_ctx_last_anytime_cut(ctx);
                        }
                    }
                });
            }
        });
        unsafe { atc_ctx_destroy(raw) };
    }

    unsafe fn atc_ctx_reserve_node_for_test(
        ctx: *mut AdaptivePlannerCtx,
        idx: u16,
        step: i64,
        agv: *const c_char,
    ) {
        let _ = atc_ctx_res_reserve_node(ctx, idx, step, step + 1, agv);
    }
}

#[cfg(test)]
mod poison_tests {
    use super::*;

    #[test]
    fn context_poison_recovery_resets_and_restores_operations() {
        unsafe {
            let ctx = atc_ctx_create();
            assert!(!ctx.is_null());
            assert_eq!(atc_ctx_is_poisoned(ctx), 0);
            let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                let mut state = (*ctx).mutate().unwrap();
                state.graph.set_dt_s(0.25);
                panic!("deliberate mutation failure");
            }));
            assert!(result.is_err());
            assert_eq!(atc_ctx_is_poisoned(ctx), 1);
            assert_eq!(atc_ctx_add_node(ctx, c"A".as_ptr(), 1, 0.0, 0.0), u16::MAX);
            assert_eq!(atc_ctx_field_slot_phi(ctx, 0, 0), f64::INFINITY);
            atc_ctx_set_dt(ctx, 0.5);
            assert_eq!(atc_ctx_is_poisoned(ctx), 1);
            assert_eq!(atc_ctx_recover_reset(ctx), 0);
            assert_eq!(atc_ctx_is_poisoned(ctx), 0);
            assert_eq!(atc_ctx_add_node(ctx, c"A".as_ptr(), 1, 0.0, 0.0), 0);
            assert!(atc_ctx_res_reserve_node(ctx, 0, 0, 5, c"robot".as_ptr()));
            // The empty validity latch also fails closed without a poison bit.
            *(*ctx).inner.lock().unwrap() = None;
            assert_eq!(atc_ctx_is_poisoned(ctx), 1);
            assert_eq!(atc_ctx_last_anytime_cut(ctx), u8::MAX);
            assert_eq!(atc_ctx_recover_reset(ctx), 0);
            atc_ctx_destroy(ctx);
            assert_eq!(atc_ctx_is_poisoned(std::ptr::null()), -1);
            assert_eq!(atc_ctx_recover_reset(std::ptr::null_mut()), -1);
        }
    }
}
