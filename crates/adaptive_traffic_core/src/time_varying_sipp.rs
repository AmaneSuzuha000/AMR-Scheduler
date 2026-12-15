//! Native Rust Time-Varying Spatiotemporal CPS-Guided SIPP (`EA-CPSIPP`) & Execution Density Field.
//!
//! Implements the Section 5 & Closure-Phase algorithmic mechanisms of `EA-CPSIPP`:
//!   1. Cumulative time-varying congestion integral `J(e, t_d)` over `[dep..arrive]`
//!      using `SlotCongestionField` + incremental `ExecDensityField(v, t)` with O(1) epoch-cached flat tables.
//!   2. Event-driven safe-interval departure sampling inside `[earliest_dep, latest_dep]`
//!      skipping multi-departure branching on clear edges (`cong < 0.05`) and sampling congestion-drop slots.
//!   3. Bounded Pareto / exact wait-cost-aware dominance per `(node, safe_interval)`:
//!      - `exact_wait_dom = true`: Label `(pa, ps)` dominates `(pb, sb)` only when
//!        `pa <= pb` and `ps + wait_cost(v, pa -> pb) <= sb + 1e-9` (noting turn-penalty at successor edges remains bounded heuristic if `beta > 0`).
//!      - `pareto_labels < inf`: explicit bounded-label anytime suboptimal search.
//!   4. Reusable `SearchScratch` arena & anytime deadline budget (`adaptive_k`, `deadline_us`).

use reservation_core::{Interval, ReservationTable};
use spacetime_planner::{PlannerGraph, SlotCongestionField};
use std::cmp::Ordering;
use std::collections::{BinaryHeap, HashMap};
use std::time::Instant;

#[derive(Copy, Clone, Debug, PartialEq)]
struct OrdF64(f64);
impl Eq for OrdF64 {}
impl Ord for OrdF64 {
    fn cmp(&self, other: &Self) -> Ordering {
        self.0.total_cmp(&other.0)
    }
}
impl PartialOrd for OrdF64 {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}

#[inline]
fn pack_key(node: u16, slot: i32) -> u64 {
    ((node as u64) << 32) | ((slot as u32) as u64)
}

/// Incremental execution-awareness field storing observed stalls / intruder / lag slippage density.
#[derive(Debug, Clone)]
pub struct ExecDensityField {
    slot_delta: i32,
    cells: HashMap<u64, f64>,
    static_node: HashMap<u16, f64>,
}

impl ExecDensityField {
    pub fn new(slot_delta: i32) -> Self {
        Self {
            slot_delta: slot_delta.max(1),
            cells: HashMap::with_capacity(256),
            static_node: HashMap::with_capacity(64),
        }
    }

    pub fn clear(&mut self) {
        self.cells.clear();
        self.static_node.clear();
    }

    pub fn decay(&mut self, factor: f64) {
        self.cells.retain(|_, v| {
            *v *= factor;
            *v >= 0.05
        });
        self.static_node.retain(|_, v| {
            *v *= factor;
            *v >= 0.05
        });
    }

    pub fn add_density(&mut self, node: u16, step: i32, delta: f64, horizon_slots: i32) {
        let base_slot = step.div_euclid(self.slot_delta);
        for ds in 0..=horizon_slots.max(0) {
            let decay = 0.7f64.powi(ds);
            let k = pack_key(node, base_slot + ds);
            let cur = self.cells.entry(k).or_insert(0.0);
            *cur = (*cur + delta * decay).min(6.0);
        }
        let sn = self.static_node.entry(node).or_insert(0.0);
        *sn = (*sn + delta).min(6.0);
    }

    #[inline]
    pub fn read(&self, node: u16, step: i32) -> f64 {
        let sl = step.div_euclid(self.slot_delta);
        let timed = self.cells.get(&pack_key(node, sl)).copied().unwrap_or(0.0);
        let stat = self.static_node.get(&node).copied().unwrap_or(0.0);
        timed.max(0.5 * stat)
    }

    #[inline]
    pub fn read_slot(&self, node: u16, slot: i32) -> f64 {
        let timed = self
            .cells
            .get(&pack_key(node, slot))
            .copied()
            .unwrap_or(0.0);
        let stat = self.static_node.get(&node).copied().unwrap_or(0.0);
        timed.max(0.5 * stat)
    }

    #[inline]
    pub fn is_empty(&self) -> bool {
        self.cells.is_empty() && self.static_node.is_empty()
    }
}

#[derive(Copy, Clone, Debug)]
pub struct AdaptiveSippParams {
    pub alpha: f64,
    pub beta: f64,
    pub gamma_cps: f64,
    pub gamma_exec: f64,
    pub time_varying_cps: bool,
    pub use_exec_field: bool,
    pub multi_departure_k: usize,
    pub pareto_labels: usize,
    pub bottleneck_boost: f64,
    pub goal_park_steps: u32,
    pub goal_park_until: Option<u32>,
    pub max_expansions: usize,
    pub exact_wait_dom: bool,
    pub event_driven_dep: bool,
    pub adaptive_k: bool,
    pub deadline_us: u64,
}

impl Default for AdaptiveSippParams {
    fn default() -> Self {
        Self {
            alpha: 1.0,
            beta: 0.5,
            gamma_cps: 3.0,
            gamma_exec: 2.0,
            time_varying_cps: true,
            use_exec_field: false,
            multi_departure_k: 4,
            pareto_labels: 3,
            bottleneck_boost: 1.0,
            goal_park_steps: 1,
            goal_park_until: None,
            max_expansions: 4500,
            exact_wait_dom: false,
            event_driven_dep: true,
            adaptive_k: true,
            deadline_us: 0,
        }
    }
}

pub struct AdaptiveSippResult {
    pub nodes: Vec<u16>,
    pub arrivals: Vec<u32>,
    pub wait_steps: u32,
    pub expansions: usize,
    pub found: bool,
    pub anytime_cut: bool,
}

#[derive(Copy, Clone)]
struct LabelRec {
    arr: u32,
    score_g: f64,
    node: u16,
    iv_idx: u16,
    parent_label: usize,
    dep: u32,
}

#[derive(Copy, Clone, Eq, PartialEq)]
struct HeapItem {
    f: OrdF64,
    label_id: usize,
    tiebreak: u64,
}
impl Ord for HeapItem {
    fn cmp(&self, other: &Self) -> Ordering {
        other
            .f
            .cmp(&self.f)
            .then_with(|| other.tiebreak.cmp(&self.tiebreak))
    }
}
impl PartialOrd for HeapItem {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}

/// Reusable arena workspace preventing per-call heap allocations in `plan()`.
pub struct SearchScratch {
    epoch: u32,
    iv_epoch: Vec<u32>,
    node_intervals: Vec<Vec<Interval>>,
    frontier_epoch: Vec<u32>,
    frontier_buckets: Vec<Vec<(u16, u32, f64)>>,
    phi_cache_epoch: Vec<u32>,
    phi_cache_cps: Vec<f64>,
    phi_cache_exec: Vec<f64>,
    phi_stride: usize,
    labels: Vec<LabelRec>,
    heap: BinaryHeap<HeapItem>,
}

impl SearchScratch {
    pub fn new() -> Self {
        Self {
            epoch: 0,
            iv_epoch: Vec::new(),
            node_intervals: Vec::new(),
            frontier_epoch: Vec::new(),
            frontier_buckets: Vec::new(),
            phi_cache_epoch: Vec::new(),
            phi_cache_cps: Vec::new(),
            phi_cache_exec: Vec::new(),
            phi_stride: 0,
            labels: Vec::with_capacity(512),
            heap: BinaryHeap::with_capacity(256),
        }
    }

    fn prepare(&mut self, n_nodes: usize, max_slots: usize) {
        self.epoch = self.epoch.wrapping_add(1);
        if self.epoch == 0 {
            self.iv_epoch.fill(0);
            self.frontier_epoch.fill(0);
            self.phi_cache_epoch.fill(0);
            self.epoch = 1;
        }
        if self.iv_epoch.len() < n_nodes {
            self.iv_epoch.resize(n_nodes, 0);
            self.node_intervals.resize_with(n_nodes, Vec::new);
            self.frontier_epoch.resize(n_nodes, 0);
            self.frontier_buckets.resize_with(n_nodes, Vec::new);
        }
        let target_stride = max_slots.max(32);
        if target_stride > self.phi_stride || self.phi_cache_epoch.len() < n_nodes * target_stride {
            self.phi_stride = target_stride;
            let total = n_nodes * target_stride;
            if total <= 3_000_000 {
                self.phi_cache_epoch.resize(total, 0);
                self.phi_cache_cps.resize(total, 0.0);
                self.phi_cache_exec.resize(total, 0.0);
            } else {
                self.phi_stride = 0;
            }
        }
        self.labels.clear();
        self.heap.clear();
    }

    #[inline]
    fn frontier_for(&mut self, node: u16) -> &mut Vec<(u16, u32, f64)> {
        let ni = node as usize;
        if self.frontier_epoch[ni] != self.epoch {
            self.frontier_epoch[ni] = self.epoch;
            self.frontier_buckets[ni].clear();
        }
        &mut self.frontier_buckets[ni]
    }

    #[inline]
    fn frontier_ref(&self, node: u16) -> &[(u16, u32, f64)] {
        let ni = node as usize;
        if self.frontier_epoch[ni] == self.epoch {
            &self.frontier_buckets[ni]
        } else {
            &[]
        }
    }
}

impl Default for SearchScratch {
    fn default() -> Self {
        Self::new()
    }
}

pub struct TimeVaryingCpsSippPlanner {
    pub default_max_expansions: usize,
}

impl TimeVaryingCpsSippPlanner {
    pub fn new(default_max_expansions: usize) -> Self {
        Self {
            default_max_expansions: default_max_expansions.max(64),
        }
    }

    /// Convenience wrapper creating a one-off scratch workspace (for Rust tests / standalone callers).
    #[allow(clippy::too_many_arguments)]
    pub fn plan(
        &self,
        graph: &PlannerGraph,
        reservations: &ReservationTable,
        field: Option<&mut SlotCongestionField>,
        exec_field: Option<&ExecDensityField>,
        start_idx: u16,
        goal_idx: u16,
        start_step: u32,
        agv_id: &str,
        horizon: u32,
        params: AdaptiveSippParams,
    ) -> AdaptiveSippResult {
        let mut scratch = SearchScratch::new();
        self.plan_with_scratch(
            &mut scratch,
            graph,
            reservations,
            field,
            exec_field,
            start_idx,
            goal_idx,
            start_step,
            agv_id,
            horizon,
            params,
        )
    }

    #[allow(clippy::too_many_arguments)]
    pub fn plan_with_scratch(
        &self,
        scratch: &mut SearchScratch,
        graph: &PlannerGraph,
        reservations: &ReservationTable,
        mut field: Option<&mut SlotCongestionField>,
        exec_field: Option<&ExecDensityField>,
        start_idx: u16,
        goal_idx: u16,
        start_step: u32,
        agv_id: &str,
        horizon: u32,
        params: AdaptiveSippParams,
    ) -> AdaptiveSippResult {
        if start_idx == u16::MAX || goal_idx == u16::MAX {
            return AdaptiveSippResult {
                nodes: Vec::new(),
                arrivals: Vec::new(),
                wait_steps: 0,
                expansions: 0,
                found: false,
                anytime_cut: false,
            };
        }
        if horizon > i32::MAX as u32 {
            return AdaptiveSippResult {
                nodes: Vec::new(),
                arrivals: Vec::new(),
                wait_steps: 0,
                expansions: 0,
                found: false,
                anytime_cut: false,
            };
        }

        let Some(start_name) = graph.node_name(start_idx) else {
            return AdaptiveSippResult {
                nodes: Vec::new(),
                arrivals: Vec::new(),
                wait_steps: 0,
                expansions: 0,
                found: false,
                anytime_cut: false,
            };
        };

        let n_nodes = graph.node_count();
        let h_table = graph.get_heuristics_time_arc(goal_idx);
        if (start_idx as usize) >= h_table.len() || !h_table[start_idx as usize].is_finite() {
            return AdaptiveSippResult {
                nodes: Vec::new(),
                arrivals: Vec::new(),
                wait_steps: 0,
                expansions: 0,
                found: false,
                anytime_cut: false,
            };
        }

        let slot_step = field
            .as_ref()
            .map(|f| f.cfg.slot_delta.max(1) as i32)
            .unwrap_or(3);
        let base_slot = (start_step as i32).div_euclid(slot_step);
        let end_slot = (horizon as i32).div_euclid(slot_step);
        let n_rel_slots = ((end_slot - base_slot) + 4).max(8) as usize;
        scratch.prepare(n_nodes, n_rel_slots);

        let cur_epoch = scratch.epoch;
        {
            let si = start_idx as usize;
            scratch.iv_epoch[si] = cur_epoch;
            scratch.node_intervals[si] = reservations.safe_intervals_node(
                start_name,
                horizon,
                graph.node_capacity(start_idx),
                Some(agv_id),
            );
        }
        let init_iv_opt = scratch.node_intervals[start_idx as usize]
            .iter()
            .position(|iv| iv.start <= (start_step as i64) && (start_step as i64) < iv.end);

        let Some(init_iv_usize) = init_iv_opt else {
            return AdaptiveSippResult {
                nodes: Vec::new(),
                arrivals: Vec::new(),
                wait_steps: 0,
                expansions: 0,
                found: false,
                anytime_cut: false,
            };
        };
        let init_iv_idx = init_iv_usize as u16;

        let eff_park_end = |arr_t: u32| -> u32 {
            params.goal_park_until.unwrap_or_else(|| {
                horizon.min(
                    arr_t
                        .saturating_add(1)
                        .saturating_add(params.goal_park_steps),
                )
            })
        };

        if start_idx == goal_idx {
            let need_end = eff_park_end(start_step);
            let s_iv_end = scratch.node_intervals[start_idx as usize][init_iv_usize].end;
            if start_step
                .checked_add(1)
                .is_some_and(|start_next| need_end <= start_next)
                || s_iv_end >= (need_end as i64)
            {
                return AdaptiveSippResult {
                    nodes: Vec::new(),
                    arrivals: Vec::new(),
                    wait_steps: 0,
                    expansions: 0,
                    found: true,
                    anytime_cut: false,
                };
            }
        }

        let dt_s = graph.dt_s();
        let alpha = params.alpha;
        let beta = params.beta;
        let gamma_cps = params.gamma_cps;
        let gamma_exec = params.gamma_exec;
        let max_k = params.multi_departure_k.max(1);
        let max_pareto = params.pareto_labels.max(1);
        let max_exp = if params.max_expansions > 0 {
            params.max_expansions
        } else {
            self.default_max_expansions
        };
        let guide_ref = graph.agv_guide(agv_id);
        let exec_active = params.use_exec_field
            && gamma_exec > 0.0
            && exec_field.map(|e| !e.is_empty()).unwrap_or(false);
        let t_start_wall = if params.deadline_us > 0 {
            Some(Instant::now())
        } else {
            None
        };

        // Cached `(cps_phi, exec_phi)` lookup using flat epoch slab when strides fit
        let read_pair = |sc: &mut SearchScratch,
                         fld: &mut Option<&mut SlotCongestionField>,
                         node: u16,
                         step: i32|
         -> (f64, f64) {
            let sl = step.div_euclid(slot_step);
            let rel = sl - base_slot;
            if sc.phi_stride > 0 && rel >= 0 && (rel as usize) < sc.phi_stride {
                let idx = (node as usize) * sc.phi_stride + (rel as usize);
                if sc.phi_cache_epoch[idx] == cur_epoch {
                    return (sc.phi_cache_cps[idx], sc.phi_cache_exec[idx]);
                }
                let cps = match fld.as_deref_mut() {
                    Some(f) => f.slot_phi_cached(node, step),
                    None => 0.0,
                };
                let exv = if exec_active {
                    exec_field.map(|e| e.read_slot(node, sl)).unwrap_or(0.0)
                } else {
                    0.0
                };
                sc.phi_cache_epoch[idx] = cur_epoch;
                sc.phi_cache_cps[idx] = cps;
                sc.phi_cache_exec[idx] = exv;
                return (cps, exv);
            }
            let cps = match fld.as_deref_mut() {
                Some(f) => f.slot_phi_cached(node, step),
                None => 0.0,
            };
            let exv = if exec_active {
                exec_field.map(|e| e.read(node, step)).unwrap_or(0.0)
            } else {
                0.0
            };
            (cps, exv)
        };

        // Compute exact waiting cost from arrival `t_a` to departure/arrival `t_b` at `node`
        let compute_wait_cost = |sc: &mut SearchScratch,
                                 fld: &mut Option<&mut SlotCongestionField>,
                                 node: u16,
                                 t_a: u32,
                                 t_b: u32|
         -> f64 {
            if t_b <= t_a {
                return 0.0;
            }
            let dw = t_b - t_a;
            let mut cost = alpha * (dw as f64);
            if gamma_cps > 0.0 || exec_active {
                let samp = dw.min(12);
                let mut w_cps = 0.0;
                let mut w_ex = 0.0;
                for ws in 1..=samp {
                    let t_q = t_a + (dw * ws) / samp;
                    let (cp, exv) = read_pair(sc, fld, node, t_q as i32);
                    w_cps += cp;
                    w_ex += exv;
                }
                if dw > 12 {
                    let scale = (dw as f64) / (samp as f64);
                    w_cps *= scale;
                    w_ex *= scale;
                }
                cost += gamma_cps * w_cps + gamma_exec * w_ex;
            }
            cost
        };

        scratch.labels.push(LabelRec {
            arr: start_step,
            score_g: 0.0,
            node: start_idx,
            iv_idx: init_iv_idx,
            parent_label: usize::MAX,
            dep: start_step,
        });
        scratch
            .frontier_for(start_idx)
            .push((init_iv_idx, start_step, 0.0));

        let mut counter = 0u64;
        let h0 = alpha * (h_table[start_idx as usize] / dt_s).floor();
        scratch.heap.push(HeapItem {
            f: OrdF64(h0),
            label_id: 0,
            tiebreak: counter,
        });

        let mut goal_label: Option<usize> = None;
        let mut expansions = 0usize;
        let mut anytime_cut = false;
        let mut eff_k_budget = max_k;
        let mut eff_pareto_budget = max_pareto;

        while let Some(HeapItem {
            f: _,
            label_id,
            tiebreak: _,
        }) = scratch.heap.pop()
        {
            let cur_lbl = scratch.labels[label_id];
            let g = cur_lbl.arr;
            let score_g = cur_lbl.score_g;
            let node = cur_lbl.node;
            let interval_idx = cur_lbl.iv_idx;
            let prev_node = if cur_lbl.parent_label == usize::MAX {
                u16::MAX
            } else {
                scratch.labels[cur_lbl.parent_label].node
            };

            // Frontier pop check
            {
                let fvec = scratch.frontier_ref(node);
                let mut dominated = false;
                if eff_pareto_budget == 1 {
                    for &(iv_e, _, ps) in fvec {
                        if iv_e == interval_idx && ps + 1e-9 < score_g {
                            dominated = true;
                            break;
                        }
                    }
                } else if params.exact_wait_dom {
                    // Quick fast check first, full wait check only if candidate exists with pa <= g
                    let mut cand_exists = false;
                    for &(iv_e, pa, ps) in fvec {
                        if iv_e == interval_idx && pa <= g && ps <= score_g + 1e-9 {
                            cand_exists = true;
                            break;
                        }
                    }
                    if cand_exists {
                        // Copy candidate timestamps to satisfy borrow checker cleanly
                        let mut cands: [(u32, f64); 8] = [(0, 0.0); 8];
                        let mut nc = 0usize;
                        for &(iv_e, pa, ps) in fvec {
                            if iv_e == interval_idx && pa <= g && ps <= score_g + 1e-9 && nc < 8 {
                                cands[nc] = (pa, ps);
                                nc += 1;
                            }
                        }
                        for &(pa, ps) in &cands[..nc] {
                            let wc = if pa == g {
                                0.0
                            } else {
                                compute_wait_cost(scratch, &mut field, node, pa, g)
                            };
                            if ps + wc + 1e-9 < score_g {
                                dominated = true;
                                break;
                            }
                        }
                    }
                } else {
                    for &(iv_e, pa, ps) in fvec {
                        if iv_e == interval_idx
                            && ((pa < g && ps <= score_g + 1e-9)
                                || (pa <= g && ps + 1e-9 < score_g))
                        {
                            dominated = true;
                            break;
                        }
                    }
                }
                if dominated {
                    continue;
                }
            }

            expansions += 1;
            if expansions > max_exp {
                anytime_cut = true;
                break;
            }
            if params.adaptive_k && expansions == (max_exp / 2).max(128) {
                eff_k_budget = 1;
                eff_pareto_budget = 1;
            }
            if let Some(t0_w) = t_start_wall {
                if (expansions & 63) == 0
                    && (t0_w.elapsed().as_micros() as u64) >= params.deadline_us
                {
                    eff_k_budget = 1;
                    eff_pareto_budget = 1;
                    anytime_cut = true;
                    if goal_label.is_some() || expansions > (max_exp / 3).max(64) {
                        break;
                    }
                }
            }

            let curr_iv = scratch.node_intervals[node as usize][interval_idx as usize];
            if node == goal_idx {
                let req_end = eff_park_end(g);
                if g
                    .checked_add(1)
                    .is_some_and(|g_next| req_end <= g_next)
                    || curr_iv.end >= (req_end as i64)
                {
                    goal_label = Some(label_id);
                    break;
                }
            }

            let curr_name = graph.node_name(node).unwrap();

            for edge in graph.out_edges(node) {
                let v = edge.dst;
                let v_name = graph.node_name(v).unwrap();
                let d = edge.traversal_steps;
                let vi = v as usize;
                if scratch.iv_epoch[vi] != cur_epoch {
                    scratch.iv_epoch[vi] = cur_epoch;
                    scratch.node_intervals[vi] = reservations.safe_intervals_node(
                        v_name,
                        horizon,
                        graph.node_capacity(v),
                        Some(agv_id),
                    );
                }
                let n_v_ivs = scratch.node_intervals[vi].len();
                let (p0, p1) = if curr_name <= v_name {
                    (curr_name, v_name)
                } else {
                    (v_name, curr_name)
                };

                let turn_pen = if beta > 0.0 {
                    beta * graph.turn_penalty(prev_node, node, v)
                } else {
                    0.0
                };
                let v_boost = if graph.out_edges(v).len() <= 2 {
                    params.bottleneck_boost
                } else {
                    1.0
                };
                let hv = h_table[vi];
                let h_val = if hv.is_finite() {
                    alpha * (hv / dt_s).floor()
                } else {
                    1e9
                };

                for v_iv_idx in 0..n_v_ivs {
                    let v_iv = scratch.node_intervals[vi][v_iv_idx];
                    let min_dep_by_arrival = g;
                    let max_dep_by_curr_iv = curr_iv.end.saturating_sub(1) as u32;
                    let min_dep_by_v = (v_iv.start as u32).saturating_sub(d);
                    if (v_iv.end as u32) <= d {
                        continue;
                    }
                    let max_dep_by_v = (v_iv.end as u32) - d - 1;
                    let earliest_dep = min_dep_by_arrival.max(min_dep_by_v);
                    let latest_dep = max_dep_by_curr_iv.min(max_dep_by_v);
                    if earliest_dep > latest_dep {
                        continue;
                    }

                    // Candidate departures with optional event-driven congestion skipping
                    let mut cand_deps: [(u32, f64); 4] = [(0, 0.0); 4];
                    let mut n_deps = 0usize;
                    let target_k = if params.time_varying_cps {
                        eff_k_budget.min(4)
                    } else {
                        1
                    };
                    let mut dep = earliest_dep;
                    let max_wait_slack = latest_dep
                        .min(earliest_dep.saturating_add(slot_step.saturating_mul(3) as u32));
                    let mut best_edge_cong = f64::INFINITY;

                    while dep <= latest_dep && n_deps < target_k {
                        let Some(arrive) = dep.checked_add(d) else {
                            break;
                        };
                        if arrive > horizon {
                            break;
                        }
                        if v == goal_idx {
                            let req_end = eff_park_end(arrive);
                            if (req_end as i64) > v_iv.end {
                                break;
                            }
                        }
                        let edge_span = Interval::new_unchecked(dep as i64, arrive as i64);
                        if reservations.is_undirected_edge_free(
                            p0,
                            p1,
                            edge_span,
                            edge.physical_capacity,
                            Some(agv_id),
                        ) {
                            let mut edge_cong = 0.0;
                            if params.time_varying_cps {
                                let n_samp = d.clamp(1, 4);
                                let mut integ_cps = 0.0;
                                let mut integ_exec = 0.0;
                                for sk in 1..=n_samp {
                                    let t_s = (u64::from(dep)
                                        + (u64::from(d) * u64::from(sk)) / u64::from(n_samp))
                                        as u32;
                                    let (cp, exv) = read_pair(scratch, &mut field, v, t_s as i32);
                                    integ_cps += cp;
                                    integ_exec += exv;
                                }
                                edge_cong = gamma_cps * v_boost * (integ_cps / (n_samp as f64));
                                if exec_active {
                                    edge_cong += gamma_exec * (integ_exec / (n_samp as f64));
                                }
                            }

                            // Event-driven pruning: keep delayed departures only if earliest has real congestion AND delayed drops noticeably
                            if params.event_driven_dep {
                                if n_deps == 0 {
                                    cand_deps[0] = (dep, edge_cong);
                                    n_deps = 1;
                                    best_edge_cong = edge_cong;
                                    if target_k <= 1
                                        || !params.time_varying_cps
                                        || edge_cong < 0.05
                                        || dep >= max_wait_slack
                                    {
                                        break;
                                    }
                                } else if edge_cong < 0.90 * best_edge_cong {
                                    cand_deps[n_deps] = (dep, edge_cong);
                                    n_deps += 1;
                                    best_edge_cong = edge_cong;
                                }
                                // Jump to next slot boundary for sharper congestion wave transitions
                                let cur_sl = (dep as i32).div_euclid(slot_step);
                                let next_boundary = cur_sl
                                    .checked_add(1)
                                    .and_then(|slot| slot.checked_mul(slot_step))
                                    .and_then(|slot| u32::try_from(slot).ok());
                                dep = match next_boundary {
                                    Some(boundary) if boundary > dep => boundary,
                                    _ => match dep.checked_add(slot_step as u32) {
                                        Some(next_dep) => next_dep,
                                        None => break,
                                    },
                                };
                            } else {
                                cand_deps[n_deps] = (dep, edge_cong);
                                n_deps += 1;
                                if target_k == 1 || dep >= max_wait_slack {
                                    break;
                                }
                                dep = match dep.checked_add(slot_step as u32) {
                                    Some(next_dep) => next_dep,
                                    None => break,
                                };
                            }
                        } else {
                            dep += 1;
                        }
                    }

                    for &(dep_t, edge_cong) in &cand_deps[..n_deps] {
                        let Some(arrive) = dep_t.checked_add(d) else {
                            continue;
                        };
                        let wait_steps = dep_t - g;
                        let wait_cost = if wait_steps > 0 {
                            compute_wait_cost(scratch, &mut field, node, g, dep_t)
                        } else {
                            0.0
                        };
                        let pen_ltm =
                            (graph.edge_penalty_q3(node, edge, dep_t, guide_ref) as f64) * 0.125;
                        let next_score = score_g
                            + wait_cost
                            + alpha * (d as f64)
                            + turn_pen
                            + edge_cong
                            + pen_ltm;

                        let is_dom = {
                            if params.exact_wait_dom {
                                let fvec = scratch.frontier_ref(v);
                                let mut cands: [(u32, f64); 8] = [(0, 0.0); 8];
                                let mut nc = 0usize;
                                for &(iv_e, pa, ps) in fvec {
                                    if iv_e == (v_iv_idx as u16)
                                        && pa <= arrive
                                        && ps <= next_score + 1e-9
                                        && nc < 8
                                    {
                                        cands[nc] = (pa, ps);
                                        nc += 1;
                                    }
                                }
                                let mut dom_flag = false;
                                for &(pa, ps) in &cands[..nc] {
                                    let wc = if pa == arrive {
                                        0.0
                                    } else {
                                        compute_wait_cost(scratch, &mut field, v, pa, arrive)
                                    };
                                    if ps + wc <= next_score + 1e-9 {
                                        dom_flag = true;
                                        break;
                                    }
                                }
                                dom_flag
                            } else {
                                let fvec = scratch.frontier_ref(v);
                                if eff_pareto_budget == 1 {
                                    fvec.iter().any(|&(iv_e, _, ps)| {
                                        iv_e == (v_iv_idx as u16) && ps <= next_score + 1e-9
                                    })
                                } else {
                                    fvec.iter().any(|&(iv_e, pa, ps)| {
                                        iv_e == (v_iv_idx as u16)
                                            && ((pa <= arrive && ps <= next_score + 1e-9)
                                                || (ps <= next_score + 0.08
                                                    && pa <= arrive.saturating_add(1)))
                                    })
                                }
                            }
                        };
                        if is_dom {
                            continue;
                        }
                        if !next_score.is_finite() {
                            continue;
                        }

                        let pvec = scratch.frontier_for(v);
                        let iv_u16 = v_iv_idx as u16;
                        if eff_pareto_budget == 1 {
                            pvec.retain(|&(iv_e, _, _)| iv_e != iv_u16);
                            pvec.push((iv_u16, arrive, next_score));
                        } else {
                            if !params.exact_wait_dom {
                                pvec.retain(|&(iv_e, pa, ps)| {
                                    !(iv_e == iv_u16 && arrive <= pa && next_score <= ps + 1e-9)
                                });
                            }
                            let mut iv_cnt = 0usize;
                            let mut worst_idx = usize::MAX;
                            let mut worst_score = f64::NEG_INFINITY;
                            for (idx_f, &(iv_e, _, ps)) in pvec.iter().enumerate() {
                                if iv_e == iv_u16 {
                                    iv_cnt += 1;
                                    if ps > worst_score {
                                        worst_score = ps;
                                        worst_idx = idx_f;
                                    }
                                }
                            }
                            if iv_cnt >= eff_pareto_budget && worst_idx != usize::MAX {
                                if next_score + 0.05 < worst_score || arrive < pvec[worst_idx].1 {
                                    pvec[worst_idx] = (iv_u16, arrive, next_score);
                                } else {
                                    continue;
                                }
                            } else {
                                pvec.push((iv_u16, arrive, next_score));
                            }
                        }

                        let new_id = scratch.labels.len();
                        scratch.labels.push(LabelRec {
                            arr: arrive,
                            score_g: next_score,
                            node: v,
                            iv_idx: iv_u16,
                            parent_label: label_id,
                            dep: dep_t,
                        });
                        counter += 1;
                        scratch.heap.push(HeapItem {
                            f: OrdF64(next_score + h_val),
                            label_id: new_id,
                            tiebreak: counter,
                        });
                    }
                }
            }
        }

        let Some(mut cur_id) = goal_label else {
            return AdaptiveSippResult {
                nodes: Vec::new(),
                arrivals: Vec::new(),
                wait_steps: 0,
                expansions,
                found: false,
                anytime_cut,
            };
        };

        let mut waypoints: Vec<(u16, u32, u32)> = Vec::with_capacity(32);
        while cur_id != usize::MAX {
            let rec = scratch.labels[cur_id];
            if rec.parent_label == usize::MAX {
                break;
            }
            waypoints.push((rec.node, rec.arr, rec.dep));
            cur_id = rec.parent_label;
        }
        waypoints.reverse();

        let mut nodes = Vec::with_capacity(waypoints.len());
        let mut arrivals = Vec::with_capacity(waypoints.len());
        let mut total_waits = 0u32;
        let mut last_arr = start_step;
        for &(v, arr, dep) in &waypoints {
            nodes.push(v);
            arrivals.push(arr);
            if dep > last_arr {
                total_waits += dep - last_arr;
            }
            last_arr = arr;
        }

        AdaptiveSippResult {
            nodes,
            arrivals,
            wait_steps: total_waits,
            expansions,
            found: true,
            anytime_cut,
        }
    }
}
