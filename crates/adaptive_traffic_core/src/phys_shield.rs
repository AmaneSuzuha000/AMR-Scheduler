//! Native Rust Physical World Geometry, Braking-Invariant Swept Shield, and Batch Kinematics/Collision Engine.
//!
//! Matches Python `geometry_and_shield.py` + `metric_world.py` + `UnifiedSweptSafeShieldProxy`
//! exact IEEE-754 floating-point semantics (verified with 0-diff differential tests) while
//! removing Python interpreter overhead from the 100+ AMR critical loop.

use std::collections::HashMap;
use std::f64::consts::{PI, TAU};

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
    if t < 0.0 {
        t = 0.0;
    } else if t > 1.0 {
        t = 1.0;
    }
    let cx = ax + t * vx;
    let cy = ay + t * vy;
    (px - cx).hypot(py - cy)
}

#[inline]
fn ccw(p1x: f64, p1y: f64, p2x: f64, p2y: f64, p3x: f64, p3y: f64) -> f64 {
    (p3y - p1y) * (p2x - p1x) - (p2y - p1y) * (p3x - p1x)
}

#[inline]
fn segments_intersect(
    ax: f64,
    ay: f64,
    bx: f64,
    by: f64,
    cx: f64,
    cy: f64,
    dx: f64,
    dy: f64,
) -> bool {
    if ax.max(bx) < cx.min(dx) || cx.max(dx) < ax.min(bx) {
        return false;
    }
    if ay.max(by) < cy.min(dy) || cy.max(dy) < ay.min(by) {
        return false;
    }
    let d1 = ccw(ax, ay, bx, by, cx, cy);
    let d2 = ccw(ax, ay, bx, by, dx, dy);
    let d3 = ccw(cx, cy, dx, dy, ax, ay);
    let d4 = ccw(cx, cy, dx, dy, bx, by);
    ((d1 > 0.0 && d2 < 0.0) || (d1 < 0.0 && d2 > 0.0))
        && ((d3 > 0.0 && d4 < 0.0) || (d3 < 0.0 && d4 > 0.0))
}

#[inline]
fn segment_hits_box(ax: f64, ay: f64, bx: f64, by: f64, box_: &BoxObstacle) -> bool {
    if ax >= box_.x_min && ax <= box_.x_max && ay >= box_.y_min && ay <= box_.y_max {
        return true;
    }
    if bx >= box_.x_min && bx <= box_.x_max && by >= box_.y_min && by <= box_.y_max {
        return true;
    }
    segments_intersect(
        ax, ay, bx, by, box_.x_min, box_.y_min, box_.x_max, box_.y_min,
    ) || segments_intersect(
        ax, ay, bx, by, box_.x_max, box_.y_min, box_.x_max, box_.y_max,
    ) || segments_intersect(
        ax, ay, bx, by, box_.x_max, box_.y_max, box_.x_min, box_.y_max,
    ) || segments_intersect(
        ax, ay, bx, by, box_.x_min, box_.y_max, box_.x_min, box_.y_min,
    )
}

#[derive(Debug, Clone)]
pub struct RustWorldMap {
    pub has_bounds: bool,
    pub x_min: f64,
    pub y_min: f64,
    pub x_max: f64,
    pub y_max: f64,
    pub cell_size: f64,
    pub boxes: Vec<BoxObstacle>,
    pub capsules: Vec<CorridorCapsule>,
    box_grid: HashMap<(i32, i32), Vec<usize>>,
    cap_grid: HashMap<(i32, i32), Vec<usize>>,
}

impl RustWorldMap {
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
        let mut box_grid: HashMap<(i32, i32), Vec<usize>> = HashMap::new();
        let pad_b = 2.0;
        for (idx, b) in boxes.iter().enumerate() {
            let gx0 = ((b.x_min - pad_b) / cs).floor() as i32;
            let gx1 = ((b.x_max + pad_b) / cs).floor() as i32;
            let gy0 = ((b.y_min - pad_b) / cs).floor() as i32;
            let gy1 = ((b.y_max + pad_b) / cs).floor() as i32;
            for gx in gx0..=gx1 {
                for gy in gy0..=gy1 {
                    box_grid.entry((gx, gy)).or_default().push(idx);
                }
            }
        }
        let mut cap_grid: HashMap<(i32, i32), Vec<usize>> = HashMap::new();
        for (idx, c) in capsules.iter().enumerate() {
            let pad = c.half_width_m + 1.5;
            let gx0 = ((c.ax.min(c.bx) - pad) / cs).floor() as i32;
            let gx1 = ((c.ax.max(c.bx) + pad) / cs).floor() as i32;
            let gy0 = ((c.ay.min(c.by) - pad) / cs).floor() as i32;
            let gy1 = ((c.ay.max(c.by) + pad) / cs).floor() as i32;
            for gx in gx0..=gx1 {
                for gy in gy0..=gy1 {
                    cap_grid.entry((gx, gy)).or_default().push(idx);
                }
            }
        }
        Self {
            has_bounds,
            x_min,
            y_min,
            x_max,
            y_max,
            cell_size: cs,
            boxes,
            capsules,
            box_grid,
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
        let cs = self.cell_size;
        let use_two = is_capsule && half_off > 1e-6;
        let (ct, st) = if use_two {
            (theta.cos() * half_off, theta.sin() * half_off)
        } else {
            (0.0, 0.0)
        };
        let centers: [(f64, f64); 2] = [(x + ct, y + st), (x - ct, y - st)];
        let cnt = if use_two { 2 } else { 1 };

        if !self.capsules.is_empty() {
            let mut worst = f64::INFINITY;
            for &(cx, cy) in &centers[..cnt] {
                let mut best_cap = -1e9;
                let gx = (cx / cs).floor() as i32;
                let gy = (cy / cs).floor() as i32;
                if let Some(cands) = self.cap_grid.get(&(gx, gy)) {
                    for &ci in cands {
                        let cap = &self.capsules[ci];
                        let d_seg = point_to_segment_dist(cx, cy, cap.ax, cap.ay, cap.bx, cap.by);
                        let margin = (cap.half_width_m - d_seg) - radius;
                        if margin > best_cap {
                            best_cap = margin;
                        }
                    }
                }
                if best_cap < -1e8 {
                    for cap in &self.capsules {
                        let d_seg = point_to_segment_dist(cx, cy, cap.ax, cap.ay, cap.bx, cap.by);
                        let margin = (cap.half_width_m - d_seg) - radius;
                        if margin > best_cap {
                            best_cap = margin;
                        }
                    }
                }
                if best_cap < worst {
                    worst = best_cap;
                }
            }
            return worst;
        }

        let mut worst = f64::INFINITY;
        let gx = (x / cs).floor() as i32;
        let gy = (y / cs).floor() as i32;
        let cands_opt = self.box_grid.get(&(gx, gy));
        for &(cx, cy) in &centers[..cnt] {
            if self.has_bounds {
                let bg = (cx - self.x_min)
                    .min(self.x_max - cx)
                    .min(cy - self.y_min)
                    .min(self.y_max - cy)
                    - radius;
                if bg < worst {
                    worst = bg;
                }
            }
            if let Some(cands) = cands_opt {
                for &bi in cands {
                    let d = self.boxes[bi].signed_distance(cx, cy) - radius;
                    if d < worst {
                        worst = d;
                    }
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
            return true;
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
    let mut worst = 9.0;
    for o in obs {
        let r_sum = radius + o.radius;
        for &(cx, cy) in &centers[..cnt] {
            let d = (o.x - cx).hypot(o.y - cy) - r_sum;
            if d < worst {
                worst = d;
            }
        }
    }
    worst
}

#[inline]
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
            if d < worst {
                worst = d;
            }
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
    let mut obs_stack = [CShieldCircle::default(); 64];
    let mut obs_heap = if n_obs > 64 {
        Vec::with_capacity(n_obs)
    } else {
        Vec::new()
    };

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
        pv = clip_val(pv + clip_val(tgt_v - pv, -dv_max, dv_max), 0.0, cfg.max_v);
        pw = clip_val(
            pw + clip_val(tgt_w - pw, -dw_max, dw_max),
            -cfg.max_omega,
            cfg.max_omega,
        );
        px += pv * pth.cos() * cfg.dt;
        py += pv * pth.sin() * cfg.dt;
        pth = wrap_pi(pth + pw * cfg.dt);

        let w_gap = world.wall_clearance(px, py, pth, cfg.radius_m, cfg.half_offset_m, is_cap)
            - cfg.wall_min_clear_m;
        if w_gap < worst {
            worst = w_gap;
        }
        let t_look = (s as f64) * cfg.dt;
        if n_obs > 0 {
            for i in 0..n_obs {
                let o = obstacles[i];
                let shifted = CShieldCircle {
                    x: o.x + o.vx * t_look,
                    y: o.y + o.vy * t_look,
                    vx: o.vx,
                    vy: o.vy,
                    radius: o.radius,
                };
                if n_obs <= 64 {
                    obs_stack[i] = shifted;
                } else {
                    obs_heap.push(shifted);
                }
            }
            let eps_t = if has_unc {
                let t_eff = t_look.min(1.0);
                1.96 * obs_pos_std_m.hypot(t_eff * obs_vel_std_mps)
            } else {
                0.0
            };
            let o_gap = obstacle_surface_clearance(
                px,
                py,
                pth,
                if n_obs <= 64 {
                    &obs_stack[..n_obs]
                } else {
                    &obs_heap[..n_obs]
                },
                cfg.radius_m,
                cfg.half_offset_m,
                is_cap,
            ) - cfg.hard_min_clear_m
                - eps_t;
            if o_gap < worst {
                worst = o_gap;
            }
        }
    }
    worst
}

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
    let dv = cfg.max_dv_dt * cfg.dt;
    let dw = cfg.max_dw_dt * cfg.dt;
    let vt_eff = clip_val(vt, 0.0, cfg.max_v * speed_factor);
    let pv = clip_val(v + clip_val(vt_eff - v, -dv, dv), 0.0, cfg.max_v);
    let pw = clip_val(w + clip_val(wt - w, -dw, dw), -cfg.max_omega, cfg.max_omega);
    let nx = x + pv * th.cos() * cfg.dt;
    let ny = y + pv * th.sin() * cfg.dt;
    let nth = wrap_pi(th + pw * cfg.dt);
    let dth = wrap_pi(nth - th);
    let mut worst_w = 9.0;
    let mut worst_o = 9.0;
    let is_cap = cfg.is_capsule != 0;
    let n_obs = obstacles.len();
    let mut obs_stack = [CShieldCircle::default(); 64];
    let mut obs_heap = if n_obs > 64 {
        Vec::with_capacity(n_obs)
    } else {
        Vec::new()
    };
    for k in 1..=5 {
        let al = (k as f64) * 0.2;
        let xk = x + (nx - x) * al;
        let yk = y + (ny - y) * al;
        let thk = wrap_pi(th + dth * al);
        let wc = world.wall_clearance(xk, yk, thk, cfg.radius_m, cfg.half_offset_m, is_cap);
        if wc < worst_w {
            worst_w = wc;
        }
        if n_obs > 0 {
            let t_k = al * cfg.dt;
            for i in 0..n_obs {
                let o = obstacles[i];
                let shifted = CShieldCircle {
                    x: o.x + o.vx * t_k,
                    y: o.y + o.vy * t_k,
                    vx: o.vx,
                    vy: o.vy,
                    radius: o.radius,
                };
                if n_obs <= 64 {
                    obs_stack[i] = shifted;
                } else {
                    obs_heap.push(shifted);
                }
            }
            let oc = obstacle_surface_clearance(
                xk,
                yk,
                thk,
                if n_obs <= 64 {
                    &obs_stack[..n_obs]
                } else {
                    &obs_heap[..n_obs]
                },
                cfg.radius_m,
                cfg.half_offset_m,
                is_cap,
            );
            if oc < worst_o {
                worst_o = oc;
            }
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
        || cfg.horizon_steps < 0
        || !cfg_values.iter().all(|v| v.is_finite())
        || !scalars.iter().all(|v| v.is_finite())
        || cfg.dt <= 0.0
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
    let m_req = evaluate_margin(
        world,
        cfg,
        x,
        y,
        theta,
        v,
        omega,
        v_req,
        w_req,
        obstacles,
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
        let mut best_m = -1e9;
        let mut best_pair = (0.0, 0.0);
        'outer: for &v_scale in &[0.80, 0.55, 0.30, 0.12, 0.0] {
            let vt = if v_scale > 0.0 { v_req * v_scale } else { 0.0 };
            for &wt in &uniq_w[..n_uw] {
                let m = evaluate_margin(
                    world,
                    cfg,
                    x,
                    y,
                    theta,
                    v,
                    omega,
                    vt,
                    wt,
                    obstacles,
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
                if cfg.is_capsule != 0 {
                    if v_scale == 0.0 && m > best_m {
                        best_m = m;
                        best_pair = (0.0, if v <= 0.15 { 0.0 } else { wt });
                    }
                } else if v_scale <= 0.30 && m > best_m {
                    best_m = m;
                    best_pair = (vt, wt);
                }
            }
        }
        found_safe.unwrap_or(CShieldResult {
            v_cmd: best_pair.0,
            omega_cmd: best_pair.1,
            intervened: 1,
            infeasible: 1,
            pred_min_clear_m: best_m,
        })
    };

    // 2. UnifiedSweptSafeShieldProxy / AdaptiveTrafficShieldProxy layer
    let req_wall_m = cfg.min_substep_wall_m;
    let req_obs_m = cfg.min_substep_obs_m + delay_infl;
    let (sw, so) = substep_clearances(
        world,
        cfg,
        x,
        y,
        theta,
        v,
        omega,
        inner_out.v_cmd,
        inner_out.omega_cmd,
        obstacles,
        speed_factor,
    );
    let (sw1, so1) = if !hardened_proxy || (speed_factor - 1.0).abs() < 1e-5 {
        (sw, so)
    } else {
        substep_clearances(
            world,
            cfg,
            x,
            y,
            theta,
            v,
            omega,
            inner_out.v_cmd,
            inner_out.omega_cmd,
            obstacles,
            1.0,
        )
    };
    let msw = sw.min(sw1);
    let mso = so.min(so1);
    if msw >= req_wall_m && (obstacles.is_empty() || mso >= req_obs_m) {
        return inner_out;
    }

    let mut best_score = (msw - req_wall_m).min(if obstacles.is_empty() {
        9.0
    } else {
        mso - req_obs_m
    });
    let mut best_pair = if hardened_proxy {
        (0.0, 0.0)
    } else {
        (inner_out.v_cmd, inner_out.omega_cmd)
    };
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
            let (cw, co) = substep_clearances(
                world,
                cfg,
                x,
                y,
                theta,
                v,
                omega,
                vt,
                wt,
                obstacles,
                speed_factor,
            );
            let (cw1, co1) = if !hardened_proxy || (speed_factor - 1.0).abs() < 1e-5 {
                (cw, co)
            } else {
                substep_clearances(world, cfg, x, y, theta, v, omega, vt, wt, obstacles, 1.0)
            };
            let mcw = cw.min(cw1);
            let mco = co.min(co1);
            let obs_ok = obstacles.is_empty() || mco >= req_obs_m;
            if mcw >= req_wall_m && obs_ok {
                let m = evaluate_margin(
                    world,
                    cfg,
                    x,
                    y,
                    theta,
                    v,
                    omega,
                    vt,
                    wt,
                    obstacles,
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
            let sc = (mcw - req_wall_m).min(if obstacles.is_empty() {
                9.0
            } else {
                mco - req_obs_m
            });
            if sc > best_score {
                best_score = sc;
                best_pair = (vt, wt);
            }
        }
    }
    CShieldResult {
        v_cmd: best_pair.0,
        omega_cmd: best_pair.1,
        intervened: 1,
        infeasible: inner_out.infeasible,
        pred_min_clear_m: best_score,
    }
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
                wall_cols += 1;
            }
            if wc < min_cl {
                min_cl = wc;
            }
            if !interp_i.is_empty() {
                let oc = obstacle_surface_clearance(
                    rx, ry, rth, &interp_i, radius, half_off, is_capsule,
                );
                if oc <= 0.0 {
                    intr_cols += 1;
                }
                if oc < min_cl {
                    min_cl = oc;
                }
            }
        }
        for i in 0..n {
            let (x1, y1, th1) = interp_r[i];
            for j in (i + 1)..n {
                let (x2, y2, th2) = interp_r[j];
                let pc =
                    pair_robot_clearance(x1, y1, th1, x2, y2, th2, radius, half_off, is_capsule);
                if pc <= 0.0 {
                    peer_cols += 1;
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
        min_clear_m: if min_cl.is_finite() { min_cl } else { 9.0 },
        wait_steps,
        active_steps,
    }
}
