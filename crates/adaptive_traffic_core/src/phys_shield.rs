//! Native Rust Physical World Geometry, Braking-Invariant Swept Shield, and Batch Kinematics/Collision Engine.
//!
//! Matches Python `geometry_and_shield.py` + `metric_world.py` + `UnifiedSweptSafeShieldProxy`
//! exact IEEE-754 floating-point semantics (verified with 0-diff differential tests) while
//! removing Python interpreter overhead from the 100+ AMR critical loop.

use std::cell::RefCell;
use std::collections::HashMap;
use std::f64::consts::{PI, TAU};

const MAX_PHYSICAL_VALUE: f64 = 1.0e9;

#[inline]
fn valid_physical_values(values: &[f64]) -> bool {
    values
        .iter()
        .all(|value| value.is_finite() && value.abs() <= MAX_PHYSICAL_VALUE)
}

#[inline]
fn clearance_min(current: f64, candidate: f64) -> f64 {
    if current.is_nan() || candidate.is_nan() {
        f64::NAN
    } else {
        current.min(candidate)
    }
}

#[derive(Copy, Clone, Debug)]
pub struct BoxObstacle {
    pub x_min: f64,
    pub y_min: f64,
    pub x_max: f64,
    pub y_max: f64,
}

impl BoxObstacle {
    #[inline]
    pub fn signed_distance(&self, px: f64, py: f64) -> f64 {
        let dx = (self.x_min - px).max(px - self.x_max);
        let dy = (self.y_min - py).max(py - self.y_max);
        if dx <= 0.0 && dy <= 0.0 {
            dx.max(dy)
        } else {
            dx.max(0.0).hypot(dy.max(0.0))
        }
    }
}

#[derive(Copy, Clone, Debug)]
pub struct CorridorCapsule {
    pub ax: f64,
    pub ay: f64,
    pub bx: f64,
    pub by: f64,
    pub half_width_m: f64,
}

#[repr(C)]
#[derive(Copy, Clone, Debug, Default)]
pub struct CShieldCircle {
    pub x: f64,
    pub y: f64,
    pub vx: f64,
    pub vy: f64,
    pub radius: f64,
}

pub const MAX_SHIELD_OBSTACLES: usize = 4096;

#[repr(C)]
#[derive(Copy, Clone, Debug, Default)]
pub struct CShieldResult {
    pub v_cmd: f64,
    pub omega_cmd: f64,
    pub intervened: u8,
    pub infeasible: u8,
    pub pred_min_clear_m: f64,
}

#[inline]
pub const fn fail_closed_shield() -> CShieldResult {
    CShieldResult {
        v_cmd: 0.0,
        omega_cmd: 0.0,
        intervened: 1,
        infeasible: 1,
        pred_min_clear_m: -1.0,
    }
}

// A zero command is an emergency stop request. A moving robot still needs physical
// deceleration, which the clearance predictions model with the acceleration limits.
fn fail_closed_with_margin(margin: f64) -> CShieldResult {
    CShieldResult {
        pred_min_clear_m: if margin.is_finite() && margin < 0.0 {
            margin
        } else {
            -1.0
        },
        ..fail_closed_shield()
    }
}

#[repr(C)]
#[derive(Copy, Clone, Debug, Default)]
pub struct CRobotState {
    pub x: f64,
    pub y: f64,
    pub theta: f64,
    pub v: f64,
    pub omega: f64,
    pub speed_factor: f64,
    pub service_rem_s: f64,
    pub phase_active: u8,
    pub cmd_v: f64,
    pub cmd_w: f64,
}

#[repr(C)]
#[derive(Copy, Clone, Debug, Default)]
pub struct CStepSummary {
    pub wall_collisions: u32,
    pub peer_collisions: u32,
    pub intruder_collisions: u32,
    pub min_clear_m: f64,
    pub wait_steps: u32,
    pub active_steps: u32,
}

#[inline(always)]
pub fn wrap_pi(ang: f64) -> f64 {
    (ang + PI).rem_euclid(TAU) - PI
}

#[inline(always)]
pub fn clip_val(v: f64, lo: f64, hi: f64) -> f64 {
    v.max(lo).min(hi)
}

#[inline]
fn point_to_segment_dist(px: f64, py: f64, ax: f64, ay: f64, bx: f64, by: f64) -> f64 {
    let vx = bx - ax;
    let vy = by - ay;
    let denom = vx * vx + vy * vy;
    if denom <= 1e-12 {
        return (px - ax).hypot(py - ay);
    }
    let mut t = ((px - ax) * vx + (py - ay) * vy) / denom;
    t = t.clamp(0.0, 1.0);
    let cx = ax + t * vx;
    let cy = ay + t * vy;
    (px - cx).hypot(py - cy)
}

#[inline]
fn segment_hits_box(ax: f64, ay: f64, bx: f64, by: f64, box_: &BoxObstacle) -> bool {
    let (dx, dy) = (bx - ax, by - ay);
    let (mut t0, mut t1) = (0.0_f64, 1.0_f64);
    for (origin, delta, minimum, maximum) in [
        (ax, dx, box_.x_min, box_.x_max),
        (ay, dy, box_.y_min, box_.y_max),
    ] {
        if delta == 0.0 {
            if origin < minimum || origin > maximum {
                return false;
            }
            continue;
        }
        let mut enter = (minimum - origin) / delta;
        let mut exit = (maximum - origin) / delta;
        if enter > exit {
            std::mem::swap(&mut enter, &mut exit);
        }
        t0 = t0.max(enter);
        t1 = t1.min(exit);
        if t0 > t1 {
            return false;
        }
    }
    t0 <= t1
}

#[derive(Copy, Clone, Debug)]
struct StaticBvhNode {
    x_min: f64,
    y_min: f64,
    x_max: f64,
    y_max: f64,
    left: Option<usize>,
    right: Option<usize>,
    obstacle: Option<usize>,
}

#[derive(Debug, Default, Clone)]
struct StaticAabbBvh {
    nodes: Vec<StaticBvhNode>,
    root: Option<usize>,
}

impl StaticAabbBvh {
    fn new(boxes: &[BoxObstacle]) -> Self {
        let mut bvh = Self {
            nodes: Vec::with_capacity(boxes.len().saturating_mul(2)),
            root: None,
        };
        if boxes.is_empty() {
            return bvh;
        }
        let mut indices: Vec<usize> = (0..boxes.len()).collect();
        bvh.root = Some(bvh.build_node(boxes, &mut indices));
        bvh
    }

    fn build_node(&mut self, boxes: &[BoxObstacle], indices: &mut [usize]) -> usize {
        let mut bounds = boxes[indices[0]];
        for &index in &indices[1..] {
            let obstacle = boxes[index];
            bounds.x_min = bounds.x_min.min(obstacle.x_min);
            bounds.y_min = bounds.y_min.min(obstacle.y_min);
            bounds.x_max = bounds.x_max.max(obstacle.x_max);
            bounds.y_max = bounds.y_max.max(obstacle.y_max);
        }
        if indices.len() == 1 {
            let index = self.nodes.len();
            self.nodes.push(StaticBvhNode {
                x_min: bounds.x_min,
                y_min: bounds.y_min,
                x_max: bounds.x_max,
                y_max: bounds.y_max,
                left: None,
                right: None,
                obstacle: Some(indices[0]),
            });
            return index;
        }

        let split_x = (bounds.x_max - bounds.x_min) >= (bounds.y_max - bounds.y_min);
        let middle = indices.len() / 2;
        indices.select_nth_unstable_by(middle, |left, right| {
            let left_box = boxes[*left];
            let right_box = boxes[*right];
            let left_center = if split_x {
                left_box.x_min * 0.5 + left_box.x_max * 0.5
            } else {
                left_box.y_min * 0.5 + left_box.y_max * 0.5
            };
            let right_center = if split_x {
                right_box.x_min * 0.5 + right_box.x_max * 0.5
            } else {
                right_box.y_min * 0.5 + right_box.y_max * 0.5
            };
            left_center.total_cmp(&right_center)
        });
        let (left_indices, right_indices) = indices.split_at_mut(middle);
        let left = self.build_node(boxes, left_indices);
        let right = self.build_node(boxes, right_indices);
        let index = self.nodes.len();
        self.nodes.push(StaticBvhNode {
            x_min: bounds.x_min,
            y_min: bounds.y_min,
            x_max: bounds.x_max,
            y_max: bounds.y_max,
            left: Some(left),
            right: Some(right),
            obstacle: None,
        });
        index
    }

    fn query(&self, bounds: (f64, f64, f64, f64), output: &mut Vec<usize>) {
        let Some(root) = self.root else {
            return;
        };
        self.query_node(root, bounds, output);
    }

    fn query_node(&self, node_index: usize, bounds: (f64, f64, f64, f64), output: &mut Vec<usize>) {
        let node = self.nodes[node_index];
        if node.x_max < bounds.0
            || bounds.2 < node.x_min
            || node.y_max < bounds.1
            || bounds.3 < node.y_min
        {
            return;
        }
        if let Some(obstacle) = node.obstacle {
            output.push(obstacle);
            return;
        }
        if let Some(left) = node.left {
            self.query_node(left, bounds, output);
        }
        if let Some(right) = node.right {
            self.query_node(right, bounds, output);
        }
    }
}

pub(crate) const ATC_WORLD_MAGIC: u64 = 0x4154_4357_4F52_4C44;

#[derive(Debug, Clone)]
pub struct RustWorldMap {
    /// Runtime tag used to reject handles for other opaque native types.
    pub(crate) magic: u64,
    pub has_bounds: bool,
    pub x_min: f64,
    pub y_min: f64,
    pub x_max: f64,
    pub y_max: f64,
    pub cell_size: f64,
    pub boxes: Vec<BoxObstacle>,
    pub capsules: Vec<CorridorCapsule>,
    box_bvh: StaticAabbBvh,
    cap_grid: HashMap<(i32, i32), Vec<usize>>,
}

impl RustWorldMap {
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        has_bounds: bool,
        x_min: f64,
        y_min: f64,
        x_max: f64,
        y_max: f64,
        cell_size: f64,
        boxes: Vec<BoxObstacle>,
        capsules: Vec<CorridorCapsule>,
    ) -> Self {
        let cs = cell_size.max(0.5);
        let mut cap_grid: HashMap<(i32, i32), Vec<usize>> = HashMap::new();
        for (idx, capsule) in capsules.iter().enumerate() {
            let pad = capsule.half_width_m + 1.5;
            let gx0 = ((capsule.ax.min(capsule.bx) - pad) / cs).floor() as i32;
            let gx1 = ((capsule.ax.max(capsule.bx) + pad) / cs).floor() as i32;
            let gy0 = ((capsule.ay.min(capsule.by) - pad) / cs).floor() as i32;
            let gy1 = ((capsule.ay.max(capsule.by) + pad) / cs).floor() as i32;
            for gx in gx0..=gx1 {
                for gy in gy0..=gy1 {
                    cap_grid.entry((gx, gy)).or_default().push(idx);
                }
            }
        }
        let box_bvh = StaticAabbBvh::new(&boxes);
        Self {
            magic: 0,
            has_bounds,
            x_min,
            y_min,
            x_max,
            y_max,
            cell_size: cs,
            boxes,
            capsules,
            box_bvh,
            cap_grid,
        }
    }

    #[inline]
    pub fn wall_clearance(
        &self,
        x: f64,
        y: f64,
        theta: f64,
        radius: f64,
        half_off: f64,
        is_capsule: bool,
    ) -> f64 {
        self.wall_clearance_with_padding(x, y, theta, radius, half_off, is_capsule, 0.0)
    }

    #[allow(clippy::too_many_arguments)]
    pub fn wall_clearance_with_padding(
        &self,
        x: f64,
        y: f64,
        theta: f64,
        radius: f64,
        half_off: f64,
        is_capsule: bool,
        extra_padding: f64,
    ) -> f64 {
        if !valid_physical_values(&[x, y, theta, radius, half_off, extra_padding])
            || radius < 0.0
            || half_off < 0.0
            || extra_padding < 0.0
        {
            return f64::NEG_INFINITY;
        }
        let use_two = is_capsule && half_off > 1e-6;
        let (ct, st) = if use_two {
            (theta.cos() * half_off, theta.sin() * half_off)
        } else {
            (0.0, 0.0)
        };
        let centers = [(x + ct, y + st), (x - ct, y - st)];
        let count = if use_two { 2 } else { 1 };
        let mut worst = f64::INFINITY;
        for &(cx, cy) in &centers[..count] {
            if self.has_bounds {
                let bound_gap = (cx - self.x_min)
                    .min(self.x_max - cx)
                    .min(cy - self.y_min)
                    .min(self.y_max - cy)
                    - radius;
                worst = clearance_min(worst, bound_gap);
            }

            if !self.capsules.is_empty() {
                let mut best_corridor = f64::NEG_INFINITY;
                for capsule in &self.capsules {
                    let distance = point_to_segment_dist(
                        cx, cy, capsule.ax, capsule.ay, capsule.bx, capsule.by,
                    );
                    let gap = capsule.half_width_m - distance - radius;
                    best_corridor = if best_corridor.is_nan() || gap.is_nan() {
                        f64::NAN
                    } else {
                        best_corridor.max(gap)
                    };
                }
                worst = clearance_min(worst, best_corridor);
            }
        }

        if !self.boxes.is_empty() {
            let expansion = half_off + radius + extra_padding;
            if !expansion.is_finite() {
                return f64::NEG_INFINITY;
            }
            let mut candidates = Vec::new();
            self.box_bvh.query(
                (x - expansion, y - expansion, x + expansion, y + expansion),
                &mut candidates,
            );
            for index in candidates {
                let obstacle = &self.boxes[index];
                for &(cx, cy) in &centers[..count] {
                    let gap = obstacle.signed_distance(cx, cy) - radius;
                    worst = clearance_min(worst, gap);
                }
            }
        }
        worst
    }

    pub fn has_line_of_sight(&self, ax: f64, ay: f64, bx: f64, by: f64) -> bool {
        if !self.boxes.is_empty() {
            for b in &self.boxes {
                if segment_hits_box(ax, ay, bx, by, b) {
                    return false;
                }
            }
        }
        if !self.capsules.is_empty() {
            let cs = self.cell_size;
            let dist = (bx - ax).hypot(by - ay);
            let n_chk = ((dist / 0.75).ceil() as usize).clamp(2, 16);
            for k in 1..n_chk {
                let al = (k as f64) / (n_chk as f64);
                let mx = ax + (bx - ax) * al;
                let my = ay + (by - ay) * al;
                let gx = (mx / cs).floor() as i32;
                let gy = (my / cs).floor() as i32;
                let mut ok = false;
                if let Some(cands) = self.cap_grid.get(&(gx, gy)) {
                    for &ci in cands {
                        let cap = &self.capsules[ci];
                        if point_to_segment_dist(mx, my, cap.ax, cap.ay, cap.bx, cap.by)
                            <= cap.half_width_m + 0.15
                        {
                            ok = true;
                            break;
                        }
                    }
                }
                if !ok {
                    return false;
                }
            }
            return true;
        }
        true
    }
}

#[inline]
pub fn obstacle_surface_clearance(
    x: f64,
    y: f64,
    theta: f64,
    obs: &[CShieldCircle],
    radius: f64,
    half_off: f64,
    is_capsule: bool,
) -> f64 {
    if obs.is_empty() {
        return 9.0;
    }
    let use_two = is_capsule && half_off > 1e-6;
    let (ct, st) = if use_two {
        (theta.cos() * half_off, theta.sin() * half_off)
    } else {
        (0.0, 0.0)
    };
    let centers: [(f64, f64); 2] = [(x + ct, y + st), (x - ct, y - st)];
    let cnt = if use_two { 2 } else { 1 };
    let mut worst = f64::INFINITY;
    for o in obs {
        let r_sum = radius + o.radius;
        for &(cx, cy) in &centers[..cnt] {
            let d = (o.x - cx).hypot(o.y - cy) - r_sum;
            worst = clearance_min(worst, d);
        }
    }
    worst
}

#[inline]
#[allow(clippy::too_many_arguments)]
pub fn pair_robot_clearance(
    x1: f64,
    y1: f64,
    th1: f64,
    x2: f64,
    y2: f64,
    th2: f64,
    radius: f64,
    half_off: f64,
    is_capsule: bool,
) -> f64 {
    let max_ext = radius + if is_capsule { half_off } else { 0.0 };
    let bound = max_ext * 2.0 + 0.5;
    if (x1 - x2).abs() > bound && (y1 - y2).abs() > bound {
        return (x1 - x2).hypot(y1 - y2) - max_ext * 2.0;
    }
    let use_two = is_capsule && half_off > 1e-6;
    if !use_two {
        return (x1 - x2).hypot(y1 - y2) - 2.0 * radius;
    }
    let c1x = th1.cos() * half_off;
    let c1y = th1.sin() * half_off;
    let c2x = th2.cos() * half_off;
    let c2y = th2.sin() * half_off;
    let a = [(x1 + c1x, y1 + c1y), (x1 - c1x, y1 - c1y)];
    let b = [(x2 + c2x, y2 + c2y), (x2 - c2x, y2 - c2y)];
    let r_sum = 2.0 * radius;
    let mut worst = f64::INFINITY;
    for &(ax, ay) in &a {
        for &(bx, by) in &b {
            let d = (ax - bx).hypot(ay - by) - r_sum;
            worst = clearance_min(worst, d);
        }
    }
    worst
}

#[repr(C)]
#[derive(Copy, Clone, Debug)]
pub struct CShieldConfig {
    pub radius_m: f64,
    pub half_offset_m: f64,
    pub is_capsule: u8,
    pub hard_min_clear_m: f64,
    pub wall_min_clear_m: f64,
    pub horizon_steps: i32,
    pub dt: f64,
    pub max_v: f64,
    pub max_omega: f64,
    pub max_dv_dt: f64,
    pub max_dw_dt: f64,
    pub min_substep_wall_m: f64,
    pub min_substep_obs_m: f64,
}

/// V1 additive heavy-load ABI. All fields are SI quantities.
#[repr(C)]
#[derive(Copy, Clone, Debug)]
pub struct CHeavyDynamicsParams {
    pub base_mass_kg: f64,
    pub payload_mass_kg: f64,
    pub mu_friction: f64,
    pub brake_decel_loaded_mps2: f64,
    pub brake_latency_s: f64,
    pub yaw_inertia_scale: f64,
}

impl CHeavyDynamicsParams {
    pub fn effective_deceleration(&self) -> Option<f64> {
        let fields = [
            self.base_mass_kg,
            self.payload_mass_kg,
            self.mu_friction,
            self.brake_decel_loaded_mps2,
            self.brake_latency_s,
            self.yaw_inertia_scale,
        ];
        if !valid_physical_values(&fields)
            || self.base_mass_kg <= 0.0
            || self.payload_mass_kg < 0.0
            || self.mu_friction <= 0.0
            || self.brake_decel_loaded_mps2 <= 0.0
            || self.brake_latency_s < 0.0
            || self.yaw_inertia_scale < 1.0
        {
            return None;
        }
        let total_mass = self.base_mass_kg + self.payload_mass_kg;
        let friction = self.mu_friction * 9.80665 * (self.base_mass_kg / total_mass);
        let effective = self.brake_decel_loaded_mps2.min(friction);
        if total_mass.is_finite()
            && friction.is_finite()
            && effective.is_finite()
            && effective > 0.0
        {
            Some(effective)
        } else {
            None
        }
    }
}

pub const HEAVY_V2_FLAG_ENHANCED_BRAKING_ZMP: u32 = 1u32;
const G: f64 = 9.80665;

/// Additive heavy-load ABI with bounded obstacle acceleration and lateral stability.
#[repr(C)]
#[derive(Copy, Clone, Debug)]
pub struct CHeavyDynamicsParamsV2 {
    pub v1: CHeavyDynamicsParams,
    pub a_obs_max_mps2: f64,
    pub mu_lat: f64,
    pub half_track_m: f64,
    pub h_cg_m: f64,
    pub eta_zmp: f64,
    pub flags: u32,
    pub reserved: u32,
}

impl CHeavyDynamicsParamsV2 {
    fn valid(&self) -> bool {
        self.v1.effective_deceleration().is_some()
            && self.flags & !HEAVY_V2_FLAG_ENHANCED_BRAKING_ZMP == 0
            && self.reserved == 0
            && [
                self.a_obs_max_mps2,
                self.mu_lat,
                self.half_track_m,
                self.h_cg_m,
                self.eta_zmp,
            ]
            .iter()
            .all(|value| value.is_finite())
            && self.a_obs_max_mps2 >= 0.0
            && (self.flags == 0
                || (self.mu_lat > 0.0
                    && self.half_track_m > 0.0
                    && self.h_cg_m > 0.0
                    && self.eta_zmp > 0.0
                    && self.eta_zmp <= 1.0))
    }

    fn coupled_deceleration(&self, lateral: f64) -> Option<f64> {
        let base = self.v1.effective_deceleration()?;
        if !lateral.is_finite() {
            return None;
        }
        if self.flags == 0 {
            return Some(base);
        }
        let lateral = lateral.abs();
        let friction_limit = self.mu_lat * G;
        let lateral_limit = friction_limit.min(self.eta_zmp * G * self.half_track_m / self.h_cg_m);
        if !friction_limit.is_finite()
            || !lateral_limit.is_finite()
            || lateral > lateral_limit
            || lateral >= friction_limit
        {
            return None;
        }
        let ratio = lateral / friction_limit;
        let longitudinal = self.v1.mu_friction
            * G
            * (self.v1.base_mass_kg / (self.v1.base_mass_kg + self.v1.payload_mass_kg))
            * (1.0 - ratio * ratio).sqrt();
        let effective = self.v1.brake_decel_loaded_mps2.min(longitudinal);
        (effective.is_finite() && effective > 0.0).then_some(effective)
    }
}

/// Returns the latency-plus-braking distance, rejecting invalid or unstable motion.
pub fn stopping_distance_m(
    speed_mps: f64,
    heavy: &CHeavyDynamicsParamsV2,
    lateral_accel_mps2: f64,
) -> Option<f64> {
    if !heavy.valid() || !speed_mps.is_finite() {
        return None;
    }
    let effective = heavy
        .coupled_deceleration(lateral_accel_mps2)?
        .min(heavy.v1.effective_deceleration()?);
    let speed = speed_mps.abs();
    let distance = speed * heavy.v1.brake_latency_s + speed * speed / (2.0 * effective);
    (distance.is_finite() && distance >= 0.0).then_some(distance)
}

// Exact IEEE-754 decomposition of finite `x` into `sig * 2^exp` with trailing zeros stripped.
// Zero maps to `(0, 0)`. Every finite `f64` is represented with zero rounding (`|sig| < 2^53`).
fn f64_to_exact_i64_pow2(x: f64) -> (i64, i32) {
    debug_assert!(x.is_finite());
    if x == 0.0 {
        return (0, 0);
    }
    let bits = x.to_bits();
    let neg = (bits >> 63) != 0;
    let biased = ((bits >> 52) & 0x7ff) as i32;
    let frac = bits & ((1u64 << 52) - 1);
    let (mut sig, mut exp) = if biased == 0 {
        (frac, -1074i32)
    } else {
        ((1u64 << 52) | frac, biased - 1075)
    };
    let tz = sig.trailing_zeros();
    sig >>= tz;
    exp += tz as i32;
    (if neg { -(sig as i64) } else { sig as i64 }, exp)
}

// Exact product of two `(i64, i32)` dyadics as `(i128, i32)` with trailing zeros stripped.
fn exact_prod_i128(a: (i64, i32), b: (i64, i32)) -> (i128, i32) {
    if a.0 == 0 || b.0 == 0 {
        return (0, 0);
    }
    let mut prod = i128::from(a.0) * i128::from(b.0);
    let mut exp = a.1 + b.1;
    let tz = prod.unsigned_abs().trailing_zeros();
    prod >>= tz;
    exp += tz as i32;
    (prod, exp)
}

// Exact IEEE-754 upward-rounded (`FE_UPWARD`) conversion of `mag * 2^exp` (`mag: u128`) to `f64`.
// Exact whenever representable; strictly rounds up by <= 1 ULP otherwise; returns `+INFINITY`
// whenever the exact mathematical value is >= 2^1024.
fn ceil_u128_pow2_to_f64(mag: u128, exp: i32) -> f64 {
    if mag == 0 {
        return 0.0;
    }
    let blen = 128 - mag.leading_zeros();
    let mut msb_exp = exp + (blen as i32) - 1;
    if msb_exp >= 1024 {
        return f64::INFINITY;
    }
    if msb_exp >= -1022 {
        let mut q = if blen <= 53 {
            mag << (53 - blen)
        } else {
            let shift = blen - 53;
            let mask = (1u128 << shift) - 1;
            (mag >> shift) + u128::from((mag & mask) != 0)
        };
        if q == (1u128 << 53) {
            q >>= 1;
            msb_exp += 1;
            if msb_exp >= 1024 {
                return f64::INFINITY;
            }
        }
        let biased = (msb_exp + 1023) as u64;
        let frac = (q as u64) & ((1u64 << 52) - 1);
        return f64::from_bits((biased << 52) | frac);
    }
    // Subnormal range (`msb_exp <= -1023`): target unit is 2^-1074.
    let s = exp + 1074;
    let sub = if s >= 0 {
        mag << (s as u32)
    } else {
        let r = (-s) as u32;
        if r >= 128 {
            1u128
        } else {
            let mask = (1u128 << r) - 1;
            (mag >> r) + u128::from((mag & mask) != 0)
        }
    };
    // If rounding carries to 2^52, `from_bits(1 << 52)` is seamlessly `f64::MIN_POSITIVE` (2^-1022).
    f64::from_bits(sub as u64)
}

// Exact 128x128 -> 256-bit unsigned multiply returning `(hi, lo)`.
fn mul_u128_wide(a: u128, b: u128) -> (u128, u128) {
    let a_lo = a & 0xffff_ffff_ffff_ffff;
    let a_hi = a >> 64;
    let b_lo = b & 0xffff_ffff_ffff_ffff;
    let b_hi = b >> 64;
    let p0 = a_lo * b_lo;
    let p1 = a_lo * b_hi;
    let p2 = a_hi * b_lo;
    let p3 = a_hi * b_hi;
    let mid = (p0 >> 64) + (p1 & 0xffff_ffff_ffff_ffff) + (p2 & 0xffff_ffff_ffff_ffff);
    let lo = (p0 & 0xffff_ffff_ffff_ffff) | (mid << 64);
    let hi = p3 + (p1 >> 64) + (p2 >> 64) + (mid >> 64);
    (hi, lo)
}

// Exact upward-rounded `f64` upper bound for `(a^2 / b) * 2^exp` (`a > 0, b > 0`) via exact
// binary long division of the 256-bit square by `b` (extracting >= 55 quotient bits + remainder).
fn ceil_u128_sq_div_u128_pow2_to_f64(a: u128, b: u128, exp: i32) -> f64 {
    debug_assert!(b > 0);
    if a == 0 {
        return 0.0;
    }
    let (hi, lo) = mul_u128_wide(a, a);
    let n_bits = if hi != 0 {
        256 - hi.leading_zeros()
    } else {
        128 - lo.leading_zeros()
    };
    let mut r: u128 = 0;
    let mut q: u128 = 0;
    let mut q_bits: u32 = 0;
    let mut q_lsb_exp: i32 = exp;
    let mut inexact = false;
    let mut bit_pos: i32 = (n_bits as i32) - 1;
    loop {
        if q_bits >= 55 {
            let tail_nonzero = if bit_pos < 0 {
                false
            } else if bit_pos >= 128 {
                let hi_mask = if bit_pos == 255 {
                    u128::MAX
                } else {
                    (1u128 << (bit_pos - 127)) - 1
                };
                (hi & hi_mask) != 0 || lo != 0
            } else {
                let lo_mask = if bit_pos == 127 {
                    u128::MAX
                } else {
                    (1u128 << (bit_pos + 1)) - 1
                };
                (lo & lo_mask) != 0
            };
            if r != 0 || tail_nonzero {
                inexact = true;
            }
            break;
        }
        if bit_pos < 0 && r == 0 {
            break;
        }
        let next_bit = if bit_pos < 0 {
            0u128
        } else if bit_pos >= 128 {
            (hi >> (bit_pos - 128)) & 1
        } else {
            (lo >> bit_pos) & 1
        };
        let carry = (r >> 127) != 0;
        r = (r << 1) | next_bit;
        let q_bit = if carry || r >= b {
            r = r.wrapping_sub(b);
            1u128
        } else {
            0u128
        };
        if q_bits > 0 || q_bit != 0 {
            q = (q << 1) | q_bit;
            q_bits += 1;
            q_lsb_exp = exp + bit_pos;
        }
        bit_pos -= 1;
    }
    if inexact {
        q += 1;
    }
    ceil_u128_pow2_to_f64(q, q_lsb_exp)
}

// Conservative pure-integer upper bound on `|p01 + p10| / 2` for arbitrary exponent spans.
fn ceil_bernstein_mid_pow2_to_f64(p01: (i128, i32), p10: (i128, i32)) -> f64 {
    let a = (p01.0.unsigned_abs(), p01.1);
    let b = (p10.0.unsigned_abs(), p10.1);
    if a.0 == 0 {
        return ceil_u128_pow2_to_f64(b.0, b.1 - 1);
    }
    if b.0 == 0 {
        return ceil_u128_pow2_to_f64(a.0, a.1 - 1);
    }
    let (hi, lo) = if a.1 >= b.1 { (a, b) } else { (b, a) };
    let d = (hi.1 - lo.1) as u32;
    let lo_ceil = if d >= 128 {
        1u128
    } else if d == 0 {
        lo.0
    } else {
        let mask = (1u128 << d) - 1;
        (lo.0 >> d) + u128::from((lo.0 & mask) != 0)
    };
    // Both operands are < 2^106, so `hi.0 + lo_ceil < 2^107` never overflows `u128`.
    ceil_u128_pow2_to_f64(hi.0 + lo_ceil, hi.1 - 1)
}

// Conservative upper bound on `max_{t in [0,1]} |(v + t*(pv - v))*(w + t*(pw - w))|`.
// Uses 100% exact `i128`/`u128`/`u256` integer arithmetic (zero floating-point rounding):
// - Exact endpoint derivative sign test certifies interior stationary point inclusion.
// - Exact algebraic vertex `|q(t*)| = (p01 - p10)^2 / (4*|p00 + p11 - p01 - p10|)` evaluated
//   via exact 256-by-128 binary long division with upward rounding whenever terms fit in `i128`.
// - Falls back to the provably conservative Bernstein enclosure `max(|p00|, |p01+p10|/2, |p11|)`
//   computed in exact integer arithmetic if non-zero product exponents span > 122 bits.
// Guaranteed >= exact mathematical maximum for all finite `f64` inputs (and `+INFINITY` on
// non-finite inputs or any peak >= 2^1024).
fn transition_lateral_accel(v: f64, w: f64, predicted_v: f64, predicted_w: f64) -> f64 {
    if ![v, w, predicted_v, predicted_w]
        .iter()
        .all(|x| x.is_finite())
    {
        return f64::INFINITY;
    }
    let ev = f64_to_exact_i64_pow2(v);
    let epv = f64_to_exact_i64_pow2(predicted_v);
    let ew = f64_to_exact_i64_pow2(w);
    let epw = f64_to_exact_i64_pow2(predicted_w);

    let p00 = exact_prod_i128(ev, ew);
    let p11 = exact_prod_i128(epv, epw);
    let p01 = exact_prod_i128(ev, epw);
    let p10 = exact_prod_i128(epv, ew);

    let mut bound = ceil_u128_pow2_to_f64(p00.0.unsigned_abs(), p00.1)
        .max(ceil_u128_pow2_to_f64(p11.0.unsigned_abs(), p11.1));

    let terms = [p00, p11, p01, p10];
    let Some(e_min) = terms.iter().filter(|t| t.0 != 0).map(|t| t.1).min() else {
        return 0.0;
    };
    let fits_i128 = terms.iter().filter(|t| t.0 != 0).all(|&(sig, exp)| {
        let blen = (128 - sig.unsigned_abs().leading_zeros()) as i64;
        let shift = i64::from(exp) - i64::from(e_min);
        shift >= 0 && blen + shift <= 122
    });

    if fits_i128 {
        let scale = |t: (i128, i32)| -> i128 {
            if t.0 == 0 {
                0
            } else {
                t.0 << ((t.1 - e_min) as u32)
            }
        };
        let s00 = scale(p00);
        let s11 = scale(p11);
        let s01 = scale(p01);
        let s10 = scale(p10);
        let d0 = s01 + s10 - 2 * s00;
        let d1 = 2 * s11 - s01 - s10;
        if (d0 > 0 && d1 < 0) || (d0 < 0 && d1 > 0) {
            let quad = s00 + s11 - s01 - s10;
            let det = s01 - s10;
            let vertex_bound = ceil_u128_sq_div_u128_pow2_to_f64(
                det.unsigned_abs(),
                4u128 * quad.unsigned_abs(),
                e_min,
            );
            bound = bound.max(vertex_bound);
        }
    } else {
        bound = bound.max(ceil_bernstein_mid_pow2_to_f64(p01, p10));
    }
    bound
}

#[derive(Copy, Clone)]
struct BrakingEnvelope {
    effective_decel: f64,
    nominal_decel: f64,
    latency: f64,
}

impl BrakingEnvelope {
    fn padding(&self, speed: f64) -> f64 {
        let v = speed.abs();
        let squared = v * v;
        if !squared.is_finite() {
            return f64::INFINITY;
        }
        let additional =
            squared / (2.0 * self.effective_decel) - squared / (2.0 * self.nominal_decel);
        if !additional.is_finite() {
            return f64::INFINITY;
        }
        v * self.latency + additional.max(0.0)
    }
}

// Scratch belongs to the calling thread. No allocation occurs for <=16 obstacles,
// and larger calls reuse flat hash heads and linked bucket arrays across candidates
// and calls. Geometry is immutable throughout a query, including concurrent FFI calls.
#[derive(Default)]
struct ObstacleGrid {
    heads: Vec<usize>,
    next: Vec<usize>,
    cells: Vec<(i64, i64)>,
    cell_m: f64,
    max_radius: f64,
    max_speed: f64,
    coordinate_scale: f64,
}

thread_local! {
    static OBSTACLE_GRID: RefCell<ObstacleGrid> = RefCell::new(ObstacleGrid::default());
}

impl ObstacleGrid {
    fn bucket(&self, gx: i64, gy: i64) -> usize {
        let hash = (gx as u64).wrapping_mul(0x9e3779b185ebca87)
            ^ (gy as u64).wrapping_mul(0xc2b2ae3d27d4eb4f);
        (hash ^ (hash >> 32)) as usize & (self.heads.len() - 1)
    }

    fn cell(&self, x: f64, y: f64) -> Option<(i64, i64)> {
        let gx = (x / self.cell_m).floor();
        let gy = (y / self.cell_m).floor();
        // Extreme finite inputs use the exact slice fallback, avoiding saturated
        // integer conversions and poorly resolved floating-point cell boundaries.
        if !gx.is_finite() || !gy.is_finite() || gx.abs().max(gy.abs()) > 1e9 {
            return None;
        }
        Some((gx as i64, gy as i64))
    }

    fn prepare(&mut self, obstacles: &[CShieldCircle], radius: f64) -> bool {
        self.max_radius = 0.0;
        self.max_speed = 0.0;
        self.coordinate_scale = 1.0;
        for o in obstacles {
            if ![o.x, o.y, o.vx, o.vy, o.radius]
                .iter()
                .all(|v| v.is_finite())
                || o.radius < 0.0
            {
                return false;
            }
            self.max_radius = self.max_radius.max(o.radius);
            self.max_speed = self.max_speed.max(o.vx.hypot(o.vy));
            self.coordinate_scale = self.coordinate_scale.max(o.x.abs()).max(o.y.abs());
        }
        self.cell_m = (2.0 * (radius + self.max_radius)).max(1.0);
        if !self.cell_m.is_finite() || !self.max_speed.is_finite() {
            return false;
        }
        self.heads
            .resize((obstacles.len() * 2).next_power_of_two(), usize::MAX);
        self.heads.fill(usize::MAX);
        self.next.resize(obstacles.len(), usize::MAX);
        self.cells.resize(obstacles.len(), (0, 0));
        for (i, o) in obstacles.iter().enumerate() {
            let Some(cell) = self.cell(o.x, o.y) else {
                return false;
            };
            let bucket = self.bucket(cell.0, cell.1);
            self.cells[i] = cell;
            self.next[i] = self.heads[bucket];
            self.heads[bucket] = i;
        }
        true
    }
}

struct DynamicObstacles<'a> {
    obstacles: &'a [CShieldCircle],
    grid: Option<&'a ObstacleGrid>,
    braking: Option<BrakingEnvelope>,
    enhanced: Option<CHeavyDynamicsParamsV2>,
    a_obs_max_mps2: f64,
}

fn with_obstacles<T>(
    obstacles: &[CShieldCircle],
    radius: f64,
    f: impl FnOnce(&DynamicObstacles<'_>) -> T,
) -> T {
    if obstacles.len() <= 16 || obstacles.len() > MAX_SHIELD_OBSTACLES {
        return f(&DynamicObstacles {
            obstacles,
            grid: None,
            braking: None,
            enhanced: None,
            a_obs_max_mps2: 0.0,
        });
    }
    OBSTACLE_GRID.with(|scratch| {
        let mut grid = scratch.borrow_mut();
        let ready = grid.prepare(obstacles, radius);
        f(&DynamicObstacles {
            obstacles,
            grid: ready.then_some(&*grid),
            braking: None,
            enhanced: None,
            a_obs_max_mps2: 0.0,
        })
    })
}

impl DynamicObstacles<'_> {
    fn braking_padding(&self, initial: f64, predicted: f64, lateral: f64) -> f64 {
        self.braking.map_or(0.0, |mut envelope| {
            if let Some(heavy) = self.enhanced {
                let Some(effective) = heavy.coupled_deceleration(lateral) else {
                    return f64::INFINITY;
                };
                envelope.effective_decel = envelope.effective_decel.min(effective);
            }
            envelope.padding(initial.abs().max(predicted.abs()))
        })
    }

    fn lateral_demand(&self, v: f64, w: f64, vt: f64, wt: f64) -> f64 {
        if self.enhanced.is_some() {
            transition_lateral_accel(v, w, vt, wt)
        } else {
            0.0
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn clearance(
        &self,
        x: f64,
        y: f64,
        theta: f64,
        time: f64,
        radius: f64,
        half_off: f64,
        is_capsule: bool,
    ) -> f64 {
        if self.obstacles.is_empty() {
            return 9.0;
        }
        let use_two = is_capsule && half_off > 1e-6;
        let (ct, st) = if use_two {
            (theta.cos() * half_off, theta.sin() * half_off)
        } else {
            (0.0, 0.0)
        };
        let centers = [(x + ct, y + st), (x - ct, y - st)];
        let centers = &centers[..if use_two { 2 } else { 1 }];
        let mut best = f64::INFINITY;
        let distance = |o: &CShieldCircle, cx: f64, cy: f64| {
            let predicted_x = o.x + o.vx * time;
            let predicted_y = o.y + o.vy * time;
            let effective_radius = if self.a_obs_max_mps2 > 0.0 {
                o.radius + 0.5 * self.a_obs_max_mps2 * time * time
            } else {
                o.radius
            };
            if !effective_radius.is_finite() {
                return f64::NEG_INFINITY;
            }
            (predicted_x - cx).hypot(predicted_y - cy) - (radius + effective_radius)
        };
        let brute_force = || {
            let mut worst = f64::INFINITY;
            for o in self.obstacles {
                for &(cx, cy) in centers {
                    worst = clearance_min(worst, distance(o, cx, cy));
                }
            }
            worst
        };
        let Some(grid) = self.grid else {
            return brute_force();
        };
        let motion = grid.max_speed * time.abs();
        let scale = grid
            .coordinate_scale
            .max(x.abs())
            .max(y.abs())
            .max(motion)
            .max(radius + grid.max_radius)
            .max(half_off);
        // Conservatively cover rounding in division, cell boundaries, predicted
        // positions, hypot and subtraction. Equality near a boundary is scanned.
        let guard = 64.0 * f64::EPSILON * scale;
        if !motion.is_finite() || !guard.is_finite() {
            return brute_force();
        }
        for &(cx, cy) in centers {
            let Some((gx, gy)) = grid.cell(cx, cy) else {
                return brute_force();
            };
            for ring in 0_i64..=8 {
                for ix in gx - ring..=gx + ring {
                    for iy in gy - ring..=gy + ring {
                        if ring > 0 && (ix - gx).abs() != ring && (iy - gy).abs() != ring {
                            continue;
                        }
                        let mut i = grid.heads[grid.bucket(ix, iy)];
                        while i != usize::MAX {
                            if grid.cells[i] == (ix, iy) {
                                best = clearance_min(best, distance(&self.obstacles[i], cx, cy));
                            }
                            i = grid.next[i];
                        }
                    }
                }
                // All unseen measured centers lie outside this square. Their
                // distance is >= the nearest square edge. Motion reduces this
                // by at most max_speed*|time| (reverse triangle inequality), and
                // surface clearance by at most radius+max_radius. Thus an unseen
                // obstacle cannot improve best when this lower bound exceeds it.
                // This proves exactness for positive AND negative clearances,
                // including the legacy 9m default bound and both capsule centers.
                let edge = (cx - (gx - ring) as f64 * grid.cell_m)
                    .min((gx + ring + 1) as f64 * grid.cell_m - cx)
                    .min(cy - (gy - ring) as f64 * grid.cell_m)
                    .min((gy + ring + 1) as f64 * grid.cell_m - cy);
                let lower = edge - motion - (radius + grid.max_radius) - guard;
                if lower > best {
                    break;
                }
                // Sparse scenes / fast intruders have a bounded exact fallback.
                // This avoids walking arbitrarily many empty cells.
                if ring == 8 {
                    return brute_force();
                }
            }
        }
        best
    }
}

#[allow(clippy::too_many_arguments)]
pub fn evaluate_margin(
    world: &RustWorldMap,
    cfg: &CShieldConfig,
    x: f64,
    y: f64,
    theta: f64,
    v: f64,
    omega: f64,
    vt: f64,
    wt: f64,
    obstacles: &[CShieldCircle],
    has_ref_wp: bool,
    wx: f64,
    wy: f64,
    obs_pos_std_m: f64,
    obs_vel_std_mps: f64,
) -> f64 {
    with_obstacles(obstacles, cfg.radius_m, |query| {
        evaluate_margin_indexed(
            world,
            cfg,
            x,
            y,
            theta,
            v,
            omega,
            vt,
            wt,
            query,
            has_ref_wp,
            wx,
            wy,
            obs_pos_std_m,
            obs_vel_std_mps,
        )
    })
}

#[allow(clippy::too_many_arguments)]
fn evaluate_margin_indexed(
    world: &RustWorldMap,
    cfg: &CShieldConfig,
    x: f64,
    y: f64,
    theta: f64,
    v: f64,
    omega: f64,
    vt: f64,
    wt: f64,
    query: &DynamicObstacles<'_>,
    has_ref_wp: bool,
    wx: f64,
    wy: f64,
    obs_pos_std_m: f64,
    obs_vel_std_mps: f64,
) -> f64 {
    let obstacles = query.obstacles;
    let mut px = x;
    let mut py = y;
    let mut pth = theta;
    let mut pv = v;
    let mut pw = omega;
    let mut worst = 9.0;
    let dv_max = cfg.max_dv_dt * cfg.dt;
    let dw_max = cfg.max_dw_dt * cfg.dt;
    let has_unc = obs_pos_std_m > 0.0 || obs_vel_std_mps > 0.0;
    let is_cap = cfg.is_capsule != 0;
    let n_obs = obstacles.len();
    let mut lateral = query.lateral_demand(v, omega, vt, wt);
    if !query.braking_padding(v, vt, lateral).is_finite() {
        return f64::NEG_INFINITY;
    }
    for s in 1..=cfg.horizon_steps {
        let tgt_v = if s == 1 { vt } else { 0.0 };
        let tgt_w = if s <= 2 {
            wt
        } else if obstacles.is_empty() && has_ref_wp {
            clip_val(
                1.6 * wrap_pi((wy - py).atan2(wx - px) - pth),
                -cfg.max_omega,
                cfg.max_omega,
            )
        } else {
            0.0
        };
        let previous_v = pv;
        let previous_w = pw;
        pv = clip_val(pv + clip_val(tgt_v - pv, -dv_max, dv_max), 0.0, cfg.max_v);
        pw = clip_val(
            pw + clip_val(tgt_w - pw, -dw_max, dw_max),
            -cfg.max_omega,
            cfg.max_omega,
        );
        px += pv * pth.cos() * cfg.dt;
        py += pv * pth.sin() * cfg.dt;
        pth = wrap_pi(pth + pw * cfg.dt);

        lateral = lateral.max(query.lateral_demand(previous_v, previous_w, pv, pw));
        let padding = query.braking_padding(v, pv, lateral);
        if !padding.is_finite() {
            return f64::NEG_INFINITY;
        }
        let w_gap = world.wall_clearance_with_padding(
            px,
            py,
            pth,
            cfg.radius_m,
            cfg.half_offset_m,
            is_cap,
            padding + cfg.wall_min_clear_m,
        ) - cfg.wall_min_clear_m
            - padding;
        worst = clearance_min(worst, w_gap);
        let t_look = (s as f64) * cfg.dt;
        if n_obs > 0 {
            let eps_t = if has_unc {
                let t_eff = t_look.min(1.0);
                1.96 * obs_pos_std_m.hypot(t_eff * obs_vel_std_mps)
            } else {
                0.0
            };
            let o_gap =
                query.clearance(px, py, pth, t_look, cfg.radius_m, cfg.half_offset_m, is_cap)
                    - cfg.hard_min_clear_m
                    - eps_t
                    - padding;
            worst = clearance_min(worst, o_gap);
        }
    }
    worst
}

#[cfg(test)]
#[allow(clippy::too_many_arguments)]
fn substep_clearances(
    world: &RustWorldMap,
    cfg: &CShieldConfig,
    x: f64,
    y: f64,
    th: f64,
    v: f64,
    w: f64,
    vt: f64,
    wt: f64,
    obstacles: &[CShieldCircle],
    speed_factor: f64,
) -> (f64, f64) {
    with_obstacles(obstacles, cfg.radius_m, |query| {
        substep_clearances_indexed(world, cfg, x, y, th, v, w, vt, wt, query, speed_factor)
    })
}

#[allow(clippy::too_many_arguments)]
fn substep_clearances_indexed(
    world: &RustWorldMap,
    cfg: &CShieldConfig,
    x: f64,
    y: f64,
    th: f64,
    v: f64,
    w: f64,
    vt: f64,
    wt: f64,
    query: &DynamicObstacles<'_>,
    speed_factor: f64,
) -> (f64, f64) {
    let obstacles = query.obstacles;
    let dv = cfg.max_dv_dt * cfg.dt;
    let dw = cfg.max_dw_dt * cfg.dt;
    let vt_eff = clip_val(vt, 0.0, cfg.max_v * speed_factor);
    let pv = clip_val(v + clip_val(vt_eff - v, -dv, dv), 0.0, cfg.max_v);
    let pw = clip_val(w + clip_val(wt - w, -dw, dw), -cfg.max_omega, cfg.max_omega);
    let lateral = query
        .lateral_demand(v, w, vt, wt)
        .max(query.lateral_demand(v, w, pv, pw));
    let padding = query.braking_padding(v, pv, lateral);
    if !padding.is_finite() {
        return (f64::NEG_INFINITY, f64::NEG_INFINITY);
    }
    let nx = x + pv * th.cos() * cfg.dt;
    let ny = y + pv * th.sin() * cfg.dt;
    let nth = wrap_pi(th + pw * cfg.dt);
    let dth = wrap_pi(nth - th);
    let mut worst_w = 9.0;
    let mut worst_o = 9.0;
    let is_cap = cfg.is_capsule != 0;
    let n_obs = obstacles.len();
    for k in 1..=5 {
        let al = (k as f64) * 0.2;
        let xk = x + (nx - x) * al;
        let yk = y + (ny - y) * al;
        let thk = wrap_pi(th + dth * al);
        let wc = world.wall_clearance_with_padding(
            xk,
            yk,
            thk,
            cfg.radius_m,
            cfg.half_offset_m,
            is_cap,
            padding + cfg.min_substep_wall_m,
        ) - padding;
        worst_w = clearance_min(worst_w, wc);
        if n_obs > 0 {
            let t_k = al * cfg.dt;
            let oc = query.clearance(xk, yk, thk, t_k, cfg.radius_m, cfg.half_offset_m, is_cap)
                - padding;
            worst_o = clearance_min(worst_o, oc);
        }
    }
    (worst_w, worst_o)
}

#[allow(clippy::too_many_arguments)]
pub fn shield_filter_unified(
    world: &RustWorldMap,
    cfg: &CShieldConfig,
    x: f64,
    y: f64,
    theta: f64,
    v: f64,
    omega: f64,
    v_cmd: f64,
    omega_cmd: f64,
    obstacles: &[CShieldCircle],
    center_w: f64,
    has_ref_wp: bool,
    wx: f64,
    wy: f64,
    obs_pos_std_m: f64,
    obs_vel_std_mps: f64,
    speed_factor: f64,
    info_delay_s: f64,
    hardened_proxy: bool,
) -> CShieldResult {
    with_obstacles(obstacles, cfg.radius_m, |query| {
        shield_filter_indexed(
            world,
            cfg,
            x,
            y,
            theta,
            v,
            omega,
            v_cmd,
            omega_cmd,
            query,
            center_w,
            has_ref_wp,
            wx,
            wy,
            obs_pos_std_m,
            obs_vel_std_mps,
            speed_factor,
            info_delay_s,
            hardened_proxy,
        )
    })
}

// HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT
// Simulation-verified braking envelope. Real workshop friction and payload braking
// curves require onsite robot commissioning calibration. Padding is applied in
// every direction, conservatively covering forward drift for any sampled heading.
// Each candidate uses the maximum initial/predicted speed so braking cannot shed
// its latency/stopping margin simply by requesting a lower command.
#[allow(clippy::too_many_arguments)]
pub fn shield_filter_heavy(
    world: &RustWorldMap,
    cfg: &CShieldConfig,
    x: f64,
    y: f64,
    theta: f64,
    v: f64,
    omega: f64,
    v_cmd: f64,
    omega_cmd: f64,
    obstacles: &[CShieldCircle],
    center_w: f64,
    has_ref_wp: bool,
    wx: f64,
    wy: f64,
    obs_pos_std_m: f64,
    obs_vel_std_mps: f64,
    speed_factor: f64,
    info_delay_s: f64,
    hardened_proxy: bool,
    heavy: &CHeavyDynamicsParams,
) -> CShieldResult {
    let Some(a_eff) = heavy.effective_deceleration() else {
        return fail_closed_shield();
    };
    if !cfg.max_dv_dt.is_finite() || cfg.max_dv_dt <= 0.0 {
        return fail_closed_shield();
    }
    let envelope = BrakingEnvelope {
        effective_decel: a_eff,
        nominal_decel: cfg.max_dv_dt,
        latency: heavy.brake_latency_s,
    };
    let mut effective_cfg = *cfg;
    effective_cfg.max_dv_dt = cfg.max_dv_dt.min(a_eff);
    effective_cfg.max_dw_dt = cfg.max_dw_dt / heavy.yaw_inertia_scale;
    // Validate original limits too, before min/division can mask invalid inputs.
    if !cfg.max_dw_dt.is_finite() || cfg.max_dw_dt < 0.0 {
        return fail_closed_shield();
    }
    with_obstacles(obstacles, cfg.radius_m, |query| {
        let heavy_query = DynamicObstacles {
            braking: Some(envelope),
            ..*query
        };
        shield_filter_indexed(
            world,
            &effective_cfg,
            x,
            y,
            theta,
            v,
            omega,
            v_cmd,
            omega_cmd,
            &heavy_query,
            center_w,
            has_ref_wp,
            wx,
            wy,
            obs_pos_std_m,
            obs_vel_std_mps,
            speed_factor,
            info_delay_s,
            hardened_proxy,
        )
    })
}

#[allow(clippy::too_many_arguments)]
pub fn shield_filter_heavy_v2(
    world: &RustWorldMap,
    cfg: &CShieldConfig,
    x: f64,
    y: f64,
    theta: f64,
    v: f64,
    omega: f64,
    v_cmd: f64,
    omega_cmd: f64,
    obstacles: &[CShieldCircle],
    center_w: f64,
    has_ref_wp: bool,
    wx: f64,
    wy: f64,
    obs_pos_std_m: f64,
    obs_vel_std_mps: f64,
    speed_factor: f64,
    info_delay_s: f64,
    hardened_proxy: bool,
    heavy: &CHeavyDynamicsParamsV2,
) -> CShieldResult {
    if !heavy.valid() {
        return fail_closed_shield();
    }
    if heavy.a_obs_max_mps2 == 0.0 && heavy.flags == 0 {
        return shield_filter_heavy(
            world,
            cfg,
            x,
            y,
            theta,
            v,
            omega,
            v_cmd,
            omega_cmd,
            obstacles,
            center_w,
            has_ref_wp,
            wx,
            wy,
            obs_pos_std_m,
            obs_vel_std_mps,
            speed_factor,
            info_delay_s,
            hardened_proxy,
            &heavy.v1,
        );
    }
    let Some(effective_decel) = heavy.v1.effective_deceleration() else {
        return fail_closed_shield();
    };
    if !cfg.max_dv_dt.is_finite()
        || cfg.max_dv_dt <= 0.0
        || !cfg.max_dw_dt.is_finite()
        || cfg.max_dw_dt < 0.0
    {
        return fail_closed_shield();
    }
    let envelope = BrakingEnvelope {
        effective_decel,
        nominal_decel: cfg.max_dv_dt,
        latency: heavy.v1.brake_latency_s,
    };
    let mut effective_cfg = *cfg;
    effective_cfg.max_dv_dt = cfg.max_dv_dt.min(effective_decel);
    effective_cfg.max_dw_dt = cfg.max_dw_dt / heavy.v1.yaw_inertia_scale;
    with_obstacles(obstacles, cfg.radius_m, |query| {
        let heavy_query = DynamicObstacles {
            // Acceleration inflation is time dependent, so use the exact slice path.
            grid: if heavy.a_obs_max_mps2 > 0.0 {
                None
            } else {
                query.grid
            },
            braking: Some(envelope),
            enhanced: (heavy.flags & HEAVY_V2_FLAG_ENHANCED_BRAKING_ZMP != 0).then_some(*heavy),
            a_obs_max_mps2: heavy.a_obs_max_mps2,
            ..*query
        };
        shield_filter_indexed(
            world,
            &effective_cfg,
            x,
            y,
            theta,
            v,
            omega,
            v_cmd,
            omega_cmd,
            &heavy_query,
            center_w,
            has_ref_wp,
            wx,
            wy,
            obs_pos_std_m,
            obs_vel_std_mps,
            speed_factor,
            info_delay_s,
            hardened_proxy,
        )
    })
}

#[allow(clippy::too_many_arguments)]
fn shield_filter_indexed(
    world: &RustWorldMap,
    cfg: &CShieldConfig,
    x: f64,
    y: f64,
    theta: f64,
    v: f64,
    omega: f64,
    v_cmd: f64,
    omega_cmd: f64,
    query: &DynamicObstacles<'_>,
    center_w: f64,
    has_ref_wp: bool,
    wx: f64,
    wy: f64,
    obs_pos_std_m: f64,
    obs_vel_std_mps: f64,
    speed_factor: f64,
    info_delay_s: f64,
    hardened_proxy: bool,
) -> CShieldResult {
    let obstacles = query.obstacles;
    let cfg_values = [
        cfg.radius_m,
        cfg.half_offset_m,
        cfg.hard_min_clear_m,
        cfg.wall_min_clear_m,
        cfg.dt,
        cfg.max_v,
        cfg.max_omega,
        cfg.max_dv_dt,
        cfg.max_dw_dt,
        cfg.min_substep_wall_m,
        cfg.min_substep_obs_m,
    ];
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
        obs_pos_std_m,
        obs_vel_std_mps,
        speed_factor,
        info_delay_s,
    ];
    if obstacles.len() > MAX_SHIELD_OBSTACLES
        || cfg.horizon_steps <= 0
        || !cfg_values.iter().all(|v| v.is_finite())
        || !scalars.iter().all(|v| v.is_finite())
        || cfg.dt <= 0.0
        // Zero geometry, clearance and motion limits are valid degenerate inputs.
        // Negative physical limits must be rejected before clamping or integration.
        || cfg_values.iter().any(|v| *v < 0.0)
        || obs_pos_std_m < 0.0
        || obs_vel_std_mps < 0.0
        || speed_factor < 0.0
        || info_delay_s < 0.0
        || ![
            cfg.max_dv_dt * cfg.dt,
            cfg.max_dw_dt * cfg.dt,
            cfg.max_v * cfg.dt,
            cfg.max_omega * cfg.dt,
            cfg.dt * f64::from(cfg.horizon_steps),
            cfg.max_v * speed_factor,
        ]
        .iter()
        .all(|v| v.is_finite())
        || obstacles.iter().any(|o| {
            ![o.x, o.y, o.vx, o.vy, o.radius]
                .iter()
                .all(|v| v.is_finite())
                || o.radius < 0.0
        })
    {
        return fail_closed_shield();
    }
    let delay_infl = if hardened_proxy && info_delay_s > 0.05 && !obstacles.is_empty() {
        0.14 * info_delay_s.min(1.0)
    } else {
        0.0
    };
    let eff_pos_std = obs_pos_std_m + delay_infl;

    // 1. Inner BrakingInvariantShield::filter
    let v_req = clip_val(v_cmd, 0.0, cfg.max_v);
    let w_req = clip_val(omega_cmd, -cfg.max_omega, cfg.max_omega);
    let m_req = evaluate_margin_indexed(
        world,
        cfg,
        x,
        y,
        theta,
        v,
        omega,
        v_req,
        w_req,
        query,
        has_ref_wp,
        wx,
        wy,
        eff_pos_std,
        obs_vel_std_mps,
    );
    let mut inner_out = if m_req >= 0.0 {
        CShieldResult {
            v_cmd: v_req,
            omega_cmd: w_req,
            intervened: 0,
            infeasible: 0,
            pred_min_clear_m: m_req,
        }
    } else {
        let mut repulse_w = center_w;
        if !obstacles.is_empty() {
            let mut best_d = f64::INFINITY;
            let mut near_o = obstacles[0];
            for &o in obstacles {
                let d = (o.x - x).hypot(o.y - y) - o.radius;
                if d < best_d {
                    best_d = d;
                    near_o = o;
                }
            }
            let ang_to_obs = wrap_pi((near_o.y - y).atan2(near_o.x - x) - theta);
            repulse_w = clip_val(
                if ang_to_obs >= 0.0 { -1.65 } else { 1.65 },
                -cfg.max_omega,
                cfg.max_omega,
            );
        }
        let w_cands = [
            w_req,
            center_w,
            repulse_w,
            0.0,
            clip_val(w_req + 0.55, -cfg.max_omega, cfg.max_omega),
            clip_val(w_req - 0.55, -cfg.max_omega, cfg.max_omega),
            clip_val(w_req + 1.10, -cfg.max_omega, cfg.max_omega),
            clip_val(w_req - 1.10, -cfg.max_omega, cfg.max_omega),
            cfg.max_omega,
            -cfg.max_omega,
        ];
        let mut uniq_w = [0.0; 10];
        let mut n_uw = 0usize;
        for wc in w_cands {
            if !uniq_w[..n_uw].iter().any(|&u| (wc - u).abs() < 1e-3) {
                uniq_w[n_uw] = wc;
                n_uw += 1;
            }
        }
        let mut found_safe: Option<CShieldResult> = None;
        let mut best_m = f64::NEG_INFINITY;
        'outer: for &v_scale in &[0.80, 0.55, 0.30, 0.12, 0.0] {
            let vt = if v_scale > 0.0 { v_req * v_scale } else { 0.0 };
            for &wt in &uniq_w[..n_uw] {
                let m = evaluate_margin_indexed(
                    world,
                    cfg,
                    x,
                    y,
                    theta,
                    v,
                    omega,
                    vt,
                    wt,
                    query,
                    has_ref_wp,
                    wx,
                    wy,
                    eff_pos_std,
                    obs_vel_std_mps,
                );
                if m >= 0.0 {
                    found_safe = Some(CShieldResult {
                        v_cmd: vt,
                        omega_cmd: wt,
                        intervened: 1,
                        infeasible: 0,
                        pred_min_clear_m: m,
                    });
                    break 'outer;
                }
                if m > best_m {
                    best_m = m;
                }
            }
        }
        match found_safe {
            Some(out) => out,
            // Exhausting the braking-invariant candidates requests an emergency stop.
            // Return immediately so the post-filter cannot replace it with motion.
            None => return fail_closed_with_margin(best_m),
        }
    };

    // 2. UnifiedSweptSafeShieldProxy / AdaptiveTrafficShieldProxy layer
    let req_wall_m = cfg.min_substep_wall_m;
    let req_obs_m = cfg.min_substep_obs_m + delay_infl;
    let (sw, so) = substep_clearances_indexed(
        world,
        cfg,
        x,
        y,
        theta,
        v,
        omega,
        inner_out.v_cmd,
        inner_out.omega_cmd,
        query,
        speed_factor,
    );
    let (sw1, so1) = if !hardened_proxy || (speed_factor - 1.0).abs() < 1e-5 {
        (sw, so)
    } else {
        substep_clearances_indexed(
            world,
            cfg,
            x,
            y,
            theta,
            v,
            omega,
            inner_out.v_cmd,
            inner_out.omega_cmd,
            query,
            1.0,
        )
    };
    let msw = clearance_min(sw, sw1);
    let mso = clearance_min(so, so1);
    if msw >= req_wall_m && (obstacles.is_empty() || mso >= req_obs_m) {
        return inner_out;
    }

    let mut best_score = (msw - req_wall_m).min(if obstacles.is_empty() {
        f64::INFINITY
    } else {
        mso - req_obs_m
    });
    let mw = cfg.max_omega;
    let v_pool = [
        0.65 * inner_out.v_cmd,
        0.35 * inner_out.v_cmd,
        0.0,
        inner_out.v_cmd,
    ];
    let w_pool = [inner_out.omega_cmd, 0.0, omega, -mw, mw, -0.9, 0.9];
    for &vt in &v_pool {
        for &wt in &w_pool {
            let (cw, co) = substep_clearances_indexed(
                world,
                cfg,
                x,
                y,
                theta,
                v,
                omega,
                vt,
                wt,
                query,
                speed_factor,
            );
            let (cw1, co1) = if !hardened_proxy || (speed_factor - 1.0).abs() < 1e-5 {
                (cw, co)
            } else {
                substep_clearances_indexed(world, cfg, x, y, theta, v, omega, vt, wt, query, 1.0)
            };
            let mcw = clearance_min(cw, cw1);
            let mco = clearance_min(co, co1);
            let obs_ok = obstacles.is_empty() || mco >= req_obs_m;
            if mcw >= req_wall_m && obs_ok {
                let m = evaluate_margin_indexed(
                    world,
                    cfg,
                    x,
                    y,
                    theta,
                    v,
                    omega,
                    vt,
                    wt,
                    query,
                    has_ref_wp,
                    wx,
                    wy,
                    eff_pos_std,
                    obs_vel_std_mps,
                );
                if m >= -1e-4 {
                    inner_out.v_cmd = vt;
                    inner_out.omega_cmd = wt;
                    inner_out.intervened = 1;
                    inner_out.infeasible = 0;
                    inner_out.pred_min_clear_m = m.min(mcw).min(mco);
                    return inner_out;
                }
            }
            let sc = clearance_min(
                mcw - req_wall_m,
                if obstacles.is_empty() {
                    f64::INFINITY
                } else {
                    mco - req_obs_m
                },
            );
            if sc > best_score {
                best_score = sc;
            }
        }
    }
    // All 28 post-filter candidates failed. Request an emergency stop even when
    // the inner horizon passed. Moving-state deceleration remains rate-limited.
    fail_closed_with_margin(best_score)
}

/// Integrates all robot unicycle dynamics & intruder bounces + M_sub=5 swept wall/peer/intruder checks.
#[allow(clippy::too_many_arguments)]
pub fn step_dynamics_and_swept_collisions(
    world: &RustWorldMap,
    robots: &mut [CRobotState],
    intruders: &mut [CShieldCircle],
    radius: f64,
    half_off: f64,
    is_capsule: bool,
    dt: f64,
    max_v: f64,
    max_omega: f64,
    max_dv_dt: f64,
    max_dw_dt: f64,
    substeps: usize,
) -> CStepSummary {
    let n = robots.len();
    let prev_r: Vec<(f64, f64, f64)> = robots.iter().map(|r| (r.x, r.y, r.theta)).collect();
    let prev_i: Vec<(f64, f64)> = intruders.iter().map(|i| (i.x, i.y)).collect();

    let dv_max = max_dv_dt * dt;
    let dw_max = max_dw_dt * dt;
    let mut wait_steps = 0u32;
    let mut active_steps = 0u32;

    for r in robots.iter_mut() {
        if r.service_rem_s > 0.0 {
            r.service_rem_s = (r.service_rem_s - dt).max(0.0);
            r.v = 0.0;
            r.omega = 0.0;
            continue;
        }
        let vc = clip_val(r.cmd_v, 0.0, max_v * r.speed_factor);
        let wc = clip_val(r.cmd_w, -max_omega, max_omega);
        r.v = clip_val(r.v + clip_val(vc - r.v, -dv_max, dv_max), 0.0, max_v);
        r.omega = clip_val(
            r.omega + clip_val(wc - r.omega, -dw_max, dw_max),
            -max_omega,
            max_omega,
        );
        r.x += r.v * r.theta.cos() * dt;
        r.y += r.v * r.theta.sin() * dt;
        r.theta = wrap_pi(r.theta + r.omega * dt);
        if r.phase_active != 0 {
            active_steps += 1;
            if r.v < 0.15 {
                wait_steps += 1;
            }
        }
    }

    let max_ext = radius + if is_capsule { half_off } else { 0.0 };
    for intr in intruders.iter_mut() {
        let nix = intr.x + intr.vx * dt;
        let niy = intr.y + intr.vy * dt;
        let blocked = robots
            .iter()
            .any(|r| (nix - r.x).hypot(niy - r.y) < max_ext + intr.radius + 0.08);
        if blocked {
            intr.vx = -intr.vx;
            intr.vy = -intr.vy;
        } else {
            intr.x = nix;
            intr.y = niy;
        }
    }

    let m = substeps.max(1);
    let mut wall_cols = 0u32;
    let mut peer_cols = 0u32;
    let mut intr_cols = 0u32;
    let mut min_cl = f64::INFINITY;
    let mut interp_r = vec![(0.0f64, 0.0f64, 0.0f64); n];
    let mut interp_i = vec![CShieldCircle::default(); intruders.len()];

    for k in 1..=m {
        let al = (k as f64) / (m as f64);
        for idx in 0..n {
            let (px, py, pth) = prev_r[idx];
            let r = &robots[idx];
            interp_r[idx] = (
                px + (r.x - px) * al,
                py + (r.y - py) * al,
                wrap_pi(pth + wrap_pi(r.theta - pth) * al),
            );
        }
        for (idx, intr) in intruders.iter().enumerate() {
            let (ix0, iy0) = prev_i[idx];
            interp_i[idx] = CShieldCircle {
                x: ix0 + (intr.x - ix0) * al,
                y: iy0 + (intr.y - iy0) * al,
                vx: intr.vx,
                vy: intr.vy,
                radius: intr.radius,
            };
        }
        for &(rx, ry, rth) in &interp_r {
            let wc = world.wall_clearance(rx, ry, rth, radius, half_off, is_capsule);
            if wc <= 0.0 {
                wall_cols = wall_cols.saturating_add(1);
            }
            if wc < min_cl {
                min_cl = wc;
            }
            if !interp_i.is_empty() {
                let oc = obstacle_surface_clearance(
                    rx, ry, rth, &interp_i, radius, half_off, is_capsule,
                );
                if oc <= 0.0 {
                    intr_cols = intr_cols.saturating_add(1);
                }
                if oc < min_cl {
                    min_cl = oc;
                }
            }
        }
        for i in 0..n {
            let (x1, y1, th1) = interp_r[i];
            for &(x2, y2, th2) in interp_r.iter().skip(i + 1) {
                let pc =
                    pair_robot_clearance(x1, y1, th1, x2, y2, th2, radius, half_off, is_capsule);
                if pc <= 0.0 {
                    peer_cols = peer_cols.saturating_add(1);
                }
                if pc < min_cl {
                    min_cl = pc;
                }
            }
        }
    }

    CStepSummary {
        wall_collisions: wall_cols,
        peer_collisions: peer_cols,
        intruder_collisions: intr_cols,
        min_clear_m: if min_cl.is_finite() { min_cl } else { -1.0 },
        wait_steps,
        active_steps,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn world() -> RustWorldMap {
        RustWorldMap::new(true, -12.0, -12.0, 12.0, 12.0, 1.0, vec![], vec![])
    }

    fn config(capsule: bool) -> CShieldConfig {
        CShieldConfig {
            radius_m: 0.3,
            half_offset_m: if capsule { 0.4 } else { 0.0 },
            is_capsule: u8::from(capsule),
            hard_min_clear_m: 0.1,
            wall_min_clear_m: 0.1,
            horizon_steps: 4,
            dt: 0.1,
            max_v: 1.0,
            max_omega: 1.0,
            max_dv_dt: 2.0,
            max_dw_dt: 2.0,
            min_substep_wall_m: 0.05,
            min_substep_obs_m: 0.05,
        }
    }

    fn filter(
        cfg: &CShieldConfig,
        obstacles: &[CShieldCircle],
        velocity: (f64, f64),
        command: (f64, f64),
        hardened: bool,
    ) -> CShieldResult {
        shield_filter_unified(
            &world(),
            cfg,
            0.0,
            0.0,
            0.0,
            velocity.0,
            velocity.1,
            command.0,
            command.1,
            obstacles,
            0.0,
            false,
            0.0,
            0.0,
            0.0,
            0.0,
            1.0,
            0.0,
            hardened,
        )
    }

    fn assert_stop(out: CShieldResult) {
        assert_eq!((out.v_cmd, out.omega_cmd), (0.0, 0.0));
        assert_eq!((out.intervened, out.infeasible), (1, 1));
        assert!(out.pred_min_clear_m.is_finite() && out.pred_min_clear_m < 0.0);
    }

    fn assert_close(actual: f64, expected: f64) {
        assert!((actual - expected).abs() <= 1e-12, "{actual} != {expected}");
    }

    // Independent brute-force oracle. Each sample computes obstacle positions
    // directly from the original observations and its own time, without scratch
    // buffers or calls to the production clearance/integration helpers.
    fn oracle_obstacle_clearance(
        cfg: &CShieldConfig,
        obstacles: &[CShieldCircle],
        pose: (f64, f64, f64),
        time: f64,
    ) -> f64 {
        let mut worst: f64 = 9.0;
        let offsets: &[f64] = if cfg.is_capsule != 0 && cfg.half_offset_m > 1e-6 {
            &[cfg.half_offset_m, -cfg.half_offset_m]
        } else {
            &[0.0]
        };
        for obstacle in obstacles {
            for &offset in offsets {
                let cx = pose.0 + pose.2.cos() * offset;
                let cy = pose.1 + pose.2.sin() * offset;
                let distance = (obstacle.x + obstacle.vx * time - cx)
                    .hypot(obstacle.y + obstacle.vy * time - cy)
                    - (cfg.radius_m + obstacle.radius);
                worst = worst.min(distance);
            }
        }
        worst
    }

    fn oracle_wrap(theta: f64) -> f64 {
        (theta + PI).rem_euclid(2.0 * PI) - PI
    }

    fn oracle_horizon(
        cfg: &CShieldConfig,
        obstacles: &[CShieldCircle],
        velocity: (f64, f64),
        command: (f64, f64),
        uncertainty: (f64, f64),
    ) -> Vec<f64> {
        let (mut x, mut y, mut theta) = (0.0, 0.0, 0.0_f64);
        let (mut v, mut omega) = velocity;
        let dv = cfg.max_dv_dt * cfg.dt;
        let dw = cfg.max_dw_dt * cfg.dt;
        let mut gaps = Vec::new();
        for step in 1..=cfg.horizon_steps {
            let target_v = if step == 1 { command.0 } else { 0.0 };
            let target_w = if step <= 2 { command.1 } else { 0.0 };
            v = (v + (target_v - v).clamp(-dv, dv)).clamp(0.0, cfg.max_v);
            omega =
                (omega + (target_w - omega).clamp(-dw, dw)).clamp(-cfg.max_omega, cfg.max_omega);
            x += v * theta.cos() * cfg.dt;
            y += v * theta.sin() * cfg.dt;
            theta = oracle_wrap(theta + omega * cfg.dt);
            let time = f64::from(step) * cfg.dt;
            let inflation = 1.96 * uncertainty.0.hypot(time.min(1.0) * uncertainty.1);
            gaps.push(
                oracle_obstacle_clearance(cfg, obstacles, (x, y, theta), time)
                    - cfg.hard_min_clear_m
                    - inflation,
            );
        }
        gaps
    }

    fn oracle_substeps(
        cfg: &CShieldConfig,
        obstacles: &[CShieldCircle],
        velocity: (f64, f64),
        command: (f64, f64),
    ) -> Vec<f64> {
        let dv = cfg.max_dv_dt * cfg.dt;
        let dw = cfg.max_dw_dt * cfg.dt;
        let vt = command.0.clamp(0.0, cfg.max_v);
        let v = (velocity.0 + (vt - velocity.0).clamp(-dv, dv)).clamp(0.0, cfg.max_v);
        let omega = (velocity.1 + (command.1 - velocity.1).clamp(-dw, dw))
            .clamp(-cfg.max_omega, cfg.max_omega);
        let nx = v * cfg.dt;
        let dtheta = oracle_wrap(oracle_wrap(omega * cfg.dt));
        (1..=5)
            .map(|step| {
                let alpha = f64::from(step) * 0.2;
                oracle_obstacle_clearance(
                    cfg,
                    obstacles,
                    (nx * alpha, 0.0, oracle_wrap(dtheta * alpha)),
                    alpha * cfg.dt,
                )
            })
            .collect()
    }

    #[test]
    fn spatial_grid_matches_exact_slice_dense_sparse_motion_and_boundaries() {
        let mut seed = 736192_u64;
        let mut random = || {
            seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
            (seed >> 11) as f64 / ((1_u64 << 53) as f64)
        };
        for count in [0, 1, 16, 17, 64, 65, 100, 128, 256, 4096] {
            for sparse in [false, true] {
                let obstacles: Vec<_> = (0..count)
                    .map(|i| CShieldCircle {
                        x: if sparse {
                            5.0 + random() * 800.0
                        } else {
                            (random() - 0.5) * 16.0
                        },
                        y: if sparse {
                            (random() - 0.5) * 800.0
                        } else {
                            (random() - 0.5) * 16.0
                        },
                        vx: (random() - 0.5) * 3.0,
                        vy: (random() - 0.5) * 3.0,
                        radius: if i % 3 == 0 { 0.9 } else { random() * 0.5 },
                    })
                    .collect();
                with_obstacles(&obstacles, 0.3, |query| {
                    for time in [0.0, 0.02, 0.1, 0.4, 1.3] {
                        let shifted: Vec<_> = obstacles
                            .iter()
                            .map(|o| CShieldCircle {
                                x: o.x + o.vx * time,
                                y: o.y + o.vy * time,
                                ..*o
                            })
                            .collect();
                        for capsule in [false, true] {
                            for x in [0.0, -2.4, 2.4 - 1e-14, 2.4 + 1e-14] {
                                let actual =
                                    query.clearance(x, 0.02, 0.37, time, 0.3, 0.4, capsule);
                                let expected = obstacle_surface_clearance(
                                    x, 0.02, 0.37, &shifted, 0.3, 0.4, capsule,
                                );
                                assert_eq!(
                                    actual.to_bits(),
                                    expected.to_bits(),
                                    "count={count}, sparse={sparse}"
                                );
                            }
                        }
                    }
                });
                for capsule in [false, true] {
                    let cfg = config(capsule);
                    for hardened in [false, true] {
                        let indexed = filter(&cfg, &obstacles, (0.8, 0.2), (0.8, 0.3), hardened);
                        let brute = DynamicObstacles {
                            obstacles: &obstacles,
                            grid: None,
                            braking: None,
                            enhanced: None,
                            a_obs_max_mps2: 0.0,
                        };
                        let expected = shield_filter_indexed(
                            &world(),
                            &cfg,
                            0.0,
                            0.0,
                            0.0,
                            0.8,
                            0.2,
                            0.8,
                            0.3,
                            &brute,
                            0.0,
                            false,
                            0.0,
                            0.0,
                            0.0,
                            0.0,
                            1.0,
                            0.0,
                            hardened,
                        );
                        assert_eq!(indexed.v_cmd.to_bits(), expected.v_cmd.to_bits());
                        assert_eq!(indexed.omega_cmd.to_bits(), expected.omega_cmd.to_bits());
                        assert_eq!(
                            indexed.pred_min_clear_m.to_bits(),
                            expected.pred_min_clear_m.to_bits()
                        );
                        assert_eq!(
                            (indexed.intervened, indexed.infeasible),
                            (expected.intervened, expected.infeasible)
                        );
                    }
                }
            }
        }
    }

    #[test]
    fn spatial_grid_all_supported_counts_and_reusable_capacity() {
        let obstacles: Vec<_> = (0..MAX_SHIELD_OBSTACLES)
            .map(|i| CShieldCircle {
                x: (i % 64) as f64 * 0.9 - 22.0,
                y: (i / 64) as f64 * 0.9 - 17.0,
                radius: 0.1 + (i % 7) as f64 * 0.04,
                ..Default::default()
            })
            .collect();
        let mut grid = ObstacleGrid::default();
        assert!(grid.prepare(&obstacles, 0.3));
        let capacities = (
            grid.heads.capacity(),
            grid.next.capacity(),
            grid.cells.capacity(),
        );
        for count in 0..=MAX_SHIELD_OBSTACLES {
            let obs = &obstacles[..count];
            if count > 16 {
                assert!(grid.prepare(obs, 0.3));
            }
            let query = DynamicObstacles {
                obstacles: obs,
                grid: (count > 16).then_some(&grid),
                braking: None,
                enhanced: None,
                a_obs_max_mps2: 0.0,
            };
            let actual = query.clearance(0.15, -0.11, 0.67, 0.0, 0.3, 0.4, true);
            let expected = obstacle_surface_clearance(0.15, -0.11, 0.67, obs, 0.3, 0.4, true);
            assert_eq!(actual.to_bits(), expected.to_bits(), "count={count}");
            assert_eq!(
                capacities,
                (
                    grid.heads.capacity(),
                    grid.next.capacity(),
                    grid.cells.capacity()
                )
            );
        }
    }

    #[test]
    fn spatial_grid_positive_clearance_and_extreme_coordinate_fallback() {
        for distance in [5.0, 8.999999999999, 9.0, 40.0, 1e200] {
            let obstacles = vec![
                CShieldCircle {
                    x: distance,
                    radius: 0.2,
                    ..Default::default()
                };
                17
            ];
            with_obstacles(&obstacles, 0.3, |query| {
                assert_eq!(
                    query
                        .clearance(0.0, 0.0, 0.0, 0.0, 0.3, 0.0, false)
                        .to_bits(),
                    obstacle_surface_clearance(0.0, 0.0, 0.0, &obstacles, 0.3, 0.0, false)
                        .to_bits()
                );
            });
        }
    }

    #[test]
    fn heavy_envelope_formula_and_yaw_limits() {
        let heavy = CHeavyDynamicsParams {
            base_mass_kg: 1500.0,
            payload_mass_kg: 4000.0,
            mu_friction: 0.35,
            brake_decel_loaded_mps2: 1.8,
            brake_latency_s: 0.15,
            yaw_inertia_scale: 1.6,
        };
        let a = heavy.effective_deceleration().unwrap();
        assert_close(a, 0.35 * 9.80665 * (1500.0 / 5500.0));
        let envelope = BrakingEnvelope {
            effective_decel: a,
            nominal_decel: 2.0,
            latency: 0.15,
        };
        assert_close(envelope.padding(1.0), 0.15 + 1.0 / (2.0 * a) - 0.25);
        assert_eq!(envelope.padding(1.0), envelope.padding(-1.0));
        let test_world = RustWorldMap::new(true, -4.0, -4.0, 4.0, 4.0, 1.0, vec![], vec![]);
        let mut cfg = config(false);
        let mut effective = cfg;
        effective.max_dv_dt = cfg.max_dv_dt.min(a);
        effective.max_dw_dt /= heavy.yaw_inertia_scale;
        let out = shield_filter_heavy(
            &test_world,
            &cfg,
            0.0,
            0.0,
            0.0,
            0.8,
            0.2,
            0.8,
            0.3,
            &[],
            0.0,
            false,
            0.0,
            0.0,
            0.0,
            0.0,
            1.0,
            0.0,
            false,
            &heavy,
        );
        let expected = shield_filter_unified(
            &test_world,
            &effective,
            0.0,
            0.0,
            0.0,
            0.8,
            0.2,
            0.8,
            0.3,
            &[],
            0.0,
            false,
            0.0,
            0.0,
            0.0,
            0.0,
            1.0,
            0.0,
            false,
        );
        assert_eq!(
            (out.v_cmd, out.omega_cmd),
            (expected.v_cmd, expected.omega_cmd)
        );
        assert_close(
            out.pred_min_clear_m,
            expected.pred_min_clear_m - envelope.padding(0.8),
        );
        cfg.max_dv_dt = 0.0;
        assert_stop(shield_filter_heavy(
            &test_world,
            &cfg,
            0.0,
            0.0,
            0.0,
            0.8,
            0.2,
            0.8,
            0.3,
            &[],
            0.0,
            false,
            0.0,
            0.0,
            0.0,
            0.0,
            1.0,
            0.0,
            false,
            &heavy,
        ));
    }

    #[test]
    fn inner_exhaustion_requests_emergency_stop_in_both_modes_and_footprints() {
        for capsule in [false, true] {
            let cfg = config(capsule);
            let obstacles = [CShieldCircle {
                x: cfg.half_offset_m + 0.3,
                radius: 0.3,
                ..Default::default()
            }];
            let mut best = f64::NEG_INFINITY;
            for scale in [0.80, 0.55, 0.30, 0.12, 0.0] {
                for wt in [0.3, 0.0, -1.0, 0.3 + 0.55, 0.3 - 0.55, 1.0, 0.3 - 1.1] {
                    let gaps =
                        oracle_horizon(&cfg, &obstacles, (0.8, 0.2), (0.8 * scale, wt), (0.0, 0.0));
                    let margin = gaps.into_iter().fold(9.0_f64, f64::min);
                    assert!(margin < 0.0);
                    best = best.max(margin);
                }
            }
            for hardened in [false, true] {
                let out = filter(&cfg, &obstacles, (0.8, 0.2), (0.8, 0.3), hardened);
                assert_stop(out);
                assert_close(out.pred_min_clear_m, best);
            }
        }
    }

    #[test]
    fn inner_pass_outer_exhaustion_requests_emergency_stop() {
        for capsule in [false, true] {
            let cfg = config(capsule);
            let obstacles = [CShieldCircle {
                x: cfg.half_offset_m,
                y: 1.5,
                vy: -30.0,
                radius: 0.3,
                ..Default::default()
            }];
            let inner_margin = evaluate_margin(
                &world(),
                &cfg,
                0.0,
                0.0,
                0.0,
                0.0,
                0.0,
                0.8,
                0.3,
                &obstacles,
                false,
                0.0,
                0.0,
                0.0,
                0.0,
            );
            assert!(inner_margin > 0.0);
            let mut best = f64::NEG_INFINITY;
            let mut count = 0;
            for vt in [0.65 * 0.8, 0.35 * 0.8, 0.0, 0.8] {
                for wt in [0.3, 0.0, 0.0, -1.0, 1.0, -0.9, 0.9] {
                    let gaps = oracle_substeps(&cfg, &obstacles, (0.0, 0.0), (vt, wt));
                    let score = gaps.into_iter().fold(9.0_f64, f64::min) - cfg.min_substep_obs_m;
                    assert!(score < 0.0);
                    best = best.max(score);
                    count += 1;
                }
            }
            assert_eq!(count, 28);
            for hardened in [false, true] {
                let out = filter(&cfg, &obstacles, (0.0, 0.0), (0.8, 0.3), hardened);
                assert_stop(out);
                assert_close(out.pred_min_clear_m, best);
            }
        }
    }

    #[test]
    fn large_moving_obstacles_match_brute_force_horizon_and_substeps() {
        for capsule in [false, true] {
            let cfg = config(capsule);
            for count in [64, 65, 100, 128] {
                for substeps in [false, true] {
                    let moving = if substeps {
                        CShieldCircle {
                            x: cfg.half_offset_m,
                            y: 1.5,
                            vy: -30.0,
                            radius: 0.3,
                            ..Default::default()
                        }
                    } else {
                        CShieldCircle {
                            x: cfg.half_offset_m + 1.2,
                            vx: -3.0,
                            radius: 0.3,
                            ..Default::default()
                        }
                    };
                    let dummy = CShieldCircle {
                        x: 1000.0,
                        y: 1000.0,
                        radius: 0.2,
                        ..Default::default()
                    };
                    let mut obstacles = vec![dummy; count];
                    obstacles[if count == 64 { 0 } else { 64 }] = moving;
                    let command = if substeps { (0.8, 0.3) } else { (0.0, 0.0) };
                    if substeps {
                        let gaps = oracle_substeps(&cfg, &obstacles, (0.0, 0.0), command);
                        assert!(gaps[0] > cfg.min_substep_obs_m);
                        assert!(gaps[1..].iter().any(|gap| *gap < 0.0));
                        let (_, actual) = substep_clearances(
                            &world(),
                            &cfg,
                            0.0,
                            0.0,
                            0.0,
                            0.0,
                            0.0,
                            command.0,
                            command.1,
                            &obstacles,
                            1.0,
                        );
                        assert_close(actual, gaps.into_iter().fold(9.0_f64, f64::min));
                    } else {
                        for uncertainty in [(0.0, 0.0), (0.03, 0.04)] {
                            let gaps =
                                oracle_horizon(&cfg, &obstacles, (0.0, 0.0), command, uncertainty);
                            assert!(gaps[0] > 0.0);
                            assert!(gaps[1..].iter().any(|gap| *gap < 0.0));
                            let actual = evaluate_margin(
                                &world(),
                                &cfg,
                                0.0,
                                0.0,
                                0.0,
                                0.0,
                                0.0,
                                command.0,
                                command.1,
                                &obstacles,
                                false,
                                0.0,
                                0.0,
                                uncertainty.0,
                                uncertainty.1,
                            );
                            assert_close(actual, gaps.into_iter().fold(9.0_f64, f64::min));
                        }
                    }
                    for hardened in [false, true] {
                        assert_stop(filter(&cfg, &obstacles, (0.0, 0.0), command, hardened));
                    }
                }
            }
        }
    }

    #[test]
    fn invalid_physical_configuration_and_nonfinite_inputs_fail_closed() {
        for capsule in [false, true] {
            for hardened in [false, true] {
                for invalid in [-0.1, f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
                    for field in 0..11 {
                        let mut cfg = config(capsule);
                        let fields = [
                            &mut cfg.radius_m,
                            &mut cfg.half_offset_m,
                            &mut cfg.hard_min_clear_m,
                            &mut cfg.wall_min_clear_m,
                            &mut cfg.dt,
                            &mut cfg.max_v,
                            &mut cfg.max_omega,
                            &mut cfg.max_dv_dt,
                            &mut cfg.max_dw_dt,
                            &mut cfg.min_substep_wall_m,
                            &mut cfg.min_substep_obs_m,
                        ];
                        *fields.into_iter().nth(field).unwrap() = invalid;
                        assert_stop(filter(&cfg, &[], (0.0, 0.0), (0.8, 0.3), hardened));
                    }
                }
                for steps in [-1, 0] {
                    let mut cfg = config(capsule);
                    cfg.horizon_steps = steps;
                    assert_stop(filter(&cfg, &[], (0.0, 0.0), (0.8, 0.3), hardened));
                }
                let cfg = config(capsule);
                for invalid in [f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
                    assert_stop(filter(&cfg, &[], (invalid, 0.0), (0.8, 0.3), hardened));
                    assert_stop(filter(&cfg, &[], (0.0, 0.0), (0.8, invalid), hardened));
                    let obstacle = CShieldCircle {
                        vx: invalid,
                        ..Default::default()
                    };
                    assert_stop(filter(&cfg, &[obstacle], (0.0, 0.0), (0.8, 0.3), hardened));
                }
                let mut overflow = cfg;
                overflow.dt = 2.0;
                overflow.max_dv_dt = f64::MAX;
                assert_stop(filter(&overflow, &[], (0.0, 0.0), (0.8, 0.3), hardened));
            }
        }
    }

    #[test]
    fn failure_diagnostics_preserve_negative_margins_and_sanitize_other_values() {
        assert_eq!(fail_closed_with_margin(-0.125).pred_min_clear_m, -0.125);
        for margin in [f64::NAN, f64::INFINITY, f64::NEG_INFINITY, 0.0, -0.0, 0.125] {
            let out = fail_closed_with_margin(margin);
            assert_stop(out);
            assert_eq!(out.pred_min_clear_m, -1.0);
        }
    }

    #[test]
    fn closed_segment_slab_clipping_handles_corners_edges_and_points() {
        let unit = BoxObstacle {
            x_min: 0.0,
            y_min: 0.0,
            x_max: 1.0,
            y_max: 1.0,
        };
        assert!(segment_hits_box(-1.0, -1.0, 2.0, 2.0, &unit));
        assert!(segment_hits_box(-1.0, 0.0, 2.0, 0.0, &unit));
        assert!(segment_hits_box(0.5, 0.5, 0.5, 0.5, &unit));
        assert!(!segment_hits_box(-1.0, -1.0, -0.1, -0.1, &unit));
        assert!(!segment_hits_box(2.0, 2.0, 2.0, 2.0, &unit));
    }

    #[test]
    fn static_bvh_has_no_false_clearances_against_exhaustive_boxes() {
        let mut seed = 0x6a09_e667_f3bc_c909_u64;
        let mut next = || {
            seed = seed.wrapping_mul(6_364_136_223_846_793_005).wrapping_add(1);
            ((seed >> 11) as f64) / ((1_u64 << 53) as f64)
        };
        for _case in 0..512 {
            let count = 1 + (next() * 48.0) as usize;
            let mut boxes = Vec::with_capacity(count);
            for _ in 0..count {
                let x = next() * 40.0 - 20.0;
                let y = next() * 40.0 - 20.0;
                let width = 0.05 + next() * 2.0;
                let height = 0.05 + next() * 2.0;
                boxes.push(BoxObstacle {
                    x_min: x,
                    y_min: y,
                    x_max: x + width,
                    y_max: y + height,
                });
            }
            let world = RustWorldMap::new(false, 0.0, 0.0, 0.0, 0.0, 1.0, boxes.clone(), vec![]);
            let x = next() * 40.0 - 20.0;
            let y = next() * 40.0 - 20.0;
            let theta = next() * TAU - PI;
            let radius = 0.3;
            let half_off = 3.1;
            let braking_pad = if next() < 0.5 { 0.0 } else { 4.75 };
            let centers = [
                (x + theta.cos() * half_off, y + theta.sin() * half_off),
                (x - theta.cos() * half_off, y - theta.sin() * half_off),
            ];
            let exhaustive = boxes
                .iter()
                .flat_map(|obstacle| {
                    centers
                        .iter()
                        .map(move |&(cx, cy)| obstacle.signed_distance(cx, cy) - radius)
                })
                .fold(f64::INFINITY, f64::min);
            let indexed =
                world.wall_clearance_with_padding(x, y, theta, radius, half_off, true, braking_pad);
            assert!(
                exhaustive - braking_pad >= 0.0 || indexed - braking_pad < 0.0,
                "BVH false clear: exhaustive={exhaustive}, indexed={indexed}, braking={braking_pad}"
            );
            if exhaustive - braking_pad < 0.0 {
                assert!((indexed - exhaustive).abs() < 1e-10);
            }
        }
    }

    #[test]
    fn static_bvh_covers_long_capsules_corridors_and_braking_padding() {
        let box_ = BoxObstacle {
            x_min: 3.0,
            y_min: -0.1,
            x_max: 3.2,
            y_max: 0.1,
        };
        let corridor = CorridorCapsule {
            ax: -5.0,
            ay: 0.0,
            bx: 5.0,
            by: 0.0,
            half_width_m: 2.0,
        };
        let world = RustWorldMap::new(false, 0.0, 0.0, 0.0, 0.0, 1.0, vec![box_], vec![corridor]);
        let clearance = world.wall_clearance(0.0, 0.0, 0.0, 0.3, 3.1, true);
        assert!((clearance + 0.4).abs() < 1e-12);

        let braking_box = BoxObstacle {
            x_min: 8.0,
            y_min: -0.1,
            x_max: 8.2,
            y_max: 0.1,
        };
        let braking_world =
            RustWorldMap::new(false, 0.0, 0.0, 0.0, 0.0, 1.0, vec![braking_box], vec![]);
        let braking_clearance =
            braking_world.wall_clearance_with_padding(0.0, 0.0, 0.0, 0.3, 3.1, true, 4.75);
        assert!(braking_clearance - 4.75 < 0.0);
    }

    #[test]
    fn line_of_sight_enforces_capsules_when_boxes_are_also_present() {
        let box_ = BoxObstacle {
            x_min: 10.0,
            y_min: 10.0,
            x_max: 11.0,
            y_max: 11.0,
        };
        let corridor = CorridorCapsule {
            ax: -5.0,
            ay: 0.0,
            bx: 5.0,
            by: 0.0,
            half_width_m: 1.0,
        };
        let world = RustWorldMap::new(
            false, 0.0, 0.0, 0.0, 0.0, 1.0, vec![box_], vec![corridor],
        );
        // Segment inside the capsule corridor clears the boxes.
        assert!(world.has_line_of_sight(0.0, 0.0, 4.0, 0.0));
        // Segment clears every box but exits the capsule corridor at y = 1.5.
        assert!(!world.has_line_of_sight(0.0, 0.0, 0.0, 3.0));
    }
}

#[cfg(test)]
mod heavy_v2_tests {
    use super::*;

    fn oil_floor() -> CHeavyDynamicsParamsV2 {
        CHeavyDynamicsParamsV2 {
            v1: CHeavyDynamicsParams {
                base_mass_kg: 1800.0,
                payload_mass_kg: 900.0,
                mu_friction: 0.15,
                brake_decel_loaded_mps2: 2.0,
                brake_latency_s: 0.55,
                yaw_inertia_scale: 1.0,
            },
            a_obs_max_mps2: 0.0,
            mu_lat: 0.15,
            half_track_m: 0.5,
            h_cg_m: 1.0,
            eta_zmp: 0.8,
            flags: HEAVY_V2_FLAG_ENHANCED_BRAKING_ZMP,
            reserved: 0,
        }
    }

    #[test]
    fn oil_floor_stopping_and_fail_closed_stability() {
        let mut heavy = oil_floor();
        let distance = stopping_distance_m(1.0, &heavy, 0.0).unwrap();
        assert!(distance >= 0.885);
        assert!((distance - 1.059858106488964).abs() < 1e-12);
        assert!(stopping_distance_m(1.0, &heavy, 1.0).unwrap() > distance);
        assert!(stopping_distance_m(1.0, &heavy, heavy.mu_lat * G).is_none());
        heavy.h_cg_m = 10.0;
        assert!(stopping_distance_m(1.0, &heavy, 0.5).is_none());
        heavy.flags = 2;
        assert!(stopping_distance_m(1.0, &heavy, 0.0).is_none());
        heavy = oil_floor();
        assert!(stopping_distance_m(f64::INFINITY, &heavy, 0.0).is_none());
        assert!(stopping_distance_m(1.0, &heavy, f64::NAN).is_none());
    }

    #[test]
    fn swept_lateral_accel_checks_interior_extremum() {
        assert_eq!(transition_lateral_accel(1.0, 0.0, 0.0, 1.0), 0.25);
        assert_eq!(transition_lateral_accel(0.0, -2.0, 2.0, 0.0), 1.0);
    }

    #[test]
    fn swept_lateral_accel_large_magnitude_overflow_fails_closed() {
        // Exact IEEE-754 counterexample where unnormalized 2*dv*dw overflows to -inf.
        let extreme = transition_lateral_accel(1e154, 0.0, 0.0, 1e154);
        assert!(extreme.is_finite());
        assert!((extreme - 2.5e307).abs() / 2.5e307 < 1e-12);
        // Exact boundary overflow counterexample: peak = 16 * 2^1020 = 2^1024 > f64::MAX.
        let w = f64::from_bits(0x7fb0_0000_0000_0000); // 2^1020
        assert_eq!(
            transition_lateral_accel(0.0, w, 49.0, w * (15.0 / 64.0)),
            f64::INFINITY
        );
        // Premature-underflow counterexample: exact peak = (2^1020 * 2^-1074) / 4 = 2^-56.
        let tiny = f64::from_bits(1); // 2^-1074
        assert_eq!(
            transition_lateral_accel(0.0, w, tiny, 0.0),
            (w * tiny) / 4.0
        );
        // 1-ULP conservative upper-bound regression: exact peak is `s`.
        let s = f64::from_bits(0x3ff7_0000_0000_0001);
        assert!(transition_lateral_accel(0.0, s, 4.0, 0.0) >= s);
        // Subnormal ceiling regression: 5 * 2^-1076 = 1.25 * 2^-1074 -> ceil = 2 * 2^-1074.
        assert_eq!(ceil_u128_pow2_to_f64(5, -1076), f64::from_bits(2));
        // Product exceeding f64::MAX must fail closed to +INFINITY, never 0.
        assert_eq!(
            transition_lateral_accel(1e200, 0.0, 0.0, 1e200),
            f64::INFINITY
        );
        assert_eq!(
            transition_lateral_accel(f64::NAN, 0.0, 0.0, 1.0),
            f64::INFINITY
        );
    }

    #[test]
    fn swept_lateral_accel_rounded_alpha_must_not_skip_interior_peak() {
        // Immediate binary64 predecessor of 0.5: p = 0.5 - 2^-54.
        // Exact stationary point t* = 1 / (1 + 2^-53) in (0, 1), peak M = 1 / (2*(1 + 2^-53)) > p.
        let p = f64::from_bits(0x3fdf_ffff_ffff_ffff);
        let bound = transition_lateral_accel(0.0, 1.0, 1.0, p);
        assert!(bound.is_finite());
        assert!(bound >= 0.5, "missed interior peak: bound={bound:?}");
        // Extreme exponent span (> 122 bits) exercises exact Bernstein fallback conservatively.
        let tiny = f64::from_bits(1);
        let far = transition_lateral_accel(tiny, 1.0, 1.0, 1.0);
        assert!(far.is_finite() && far >= 1.0);
    }
}
