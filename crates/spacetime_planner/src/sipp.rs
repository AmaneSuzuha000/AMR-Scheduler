//! Safe Interval Path Planning with immutable path labels and Pareto dominance.

use crate::astar::{
    sort_blocker_hits, CpsSearchParams, CpsSearchResult, IndexedPath, OrdF64, PlannedPath,
};
use crate::graph::PlannerGraph;
use crate::slot_field::SlotCongestionField;
use reservation_core::{Interval, ReservationTable};
use std::cmp::Ordering;
use std::collections::{BinaryHeap, HashMap};

#[derive(Clone, Copy)]
struct Label {
    node: u16,
    interval: usize,
    arrival: u32,
    cost: f64,
    parent: Option<usize>,
    departure: u32,
}

#[derive(Clone, Copy, Eq, PartialEq)]
struct SearchItem {
    estimate: OrdF64,
    label: usize,
}

impl Ord for SearchItem {
    fn cmp(&self, other: &Self) -> Ordering {
        other
            .estimate
            .cmp(&self.estimate)
            .then_with(|| other.label.cmp(&self.label))
    }
}

impl PartialOrd for SearchItem {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}

struct SearchBudget {
    used: usize,
    limit: usize,
}

impl SearchBudget {
    fn charge(&mut self) -> Option<()> {
        if self.used >= self.limit {
            return None;
        }
        self.used += 1;
        Some(())
    }
}

fn wait_cost(
    node: u16,
    start: u32,
    end: u32,
    params: CpsSearchParams,
    field: Option<&SlotCongestionField>,
    budget: &mut SearchBudget,
) -> Option<f64> {
    let mut cost = params.alpha * f64::from(end.checked_sub(start)?);
    if params.gamma > 0.0 {
        if let Some(field) = field {
            for step in start..end {
                budget.charge()?;
                let tick = i32::try_from(step.checked_add(1)?).ok()?;
                let congestion = field.slot_phi_read(node, tick);
                if !congestion.is_finite() || congestion < 0.0 {
                    return None;
                }
                cost += params.gamma * congestion;
            }
        }
    }
    cost.is_finite().then_some(cost)
}

fn dominates(
    earlier: Label,
    later: Label,
    params: CpsSearchParams,
    field: Option<&SlotCongestionField>,
    budget: &mut SearchBudget,
) -> Option<bool> {
    budget.charge()?;
    if earlier.arrival > later.arrival {
        return Some(false);
    }
    let continuation_cost = wait_cost(
        earlier.node,
        earlier.arrival,
        later.arrival,
        params,
        field,
        budget,
    )?;
    Some(earlier.cost + continuation_cost <= later.cost)
}

fn parking_end(arrival: u32, horizon: u32, params: CpsSearchParams) -> Option<u32> {
    let occupied_until = arrival.checked_add(1)?;
    match params.goal_park_until {
        Some(end) => Some(end.max(occupied_until)),
        None => occupied_until
            .checked_add(params.goal_park_steps)
            .map(|end| end.min(horizon)),
    }
}

fn reconstruct(arena: &[Label], mut index: usize) -> Option<IndexedPath> {
    let mut nodes = Vec::new();
    let mut arrivals = Vec::new();
    let mut wait_steps = 0u32;
    while let Some(parent) = arena[index].parent {
        // A parent always precedes its child in the append-only arena.
        if parent >= index {
            return None;
        }
        let label = arena[index];
        nodes.push(label.node);
        arrivals.push(label.arrival);
        wait_steps = wait_steps.checked_add(label.departure.checked_sub(arena[parent].arrival)?)?;
        index = parent;
    }
    nodes.reverse();
    arrivals.reverse();
    Some(IndexedPath {
        nodes,
        arrivals,
        wait_steps,
    })
}

#[derive(Debug, Clone)]
pub struct SippPlanner {
    pub max_expansions: usize,
}

impl Default for SippPlanner {
    fn default() -> Self {
        Self::new(0)
    }
}

impl SippPlanner {
    pub fn new(max_expansions: usize) -> Self {
        Self {
            max_expansions: if max_expansions == 0 {
                50_000
            } else {
                max_expansions
            },
        }
    }

    #[allow(clippy::too_many_arguments)] // Preserve the public planner call signature.
    pub fn plan(
        &self,
        graph: &PlannerGraph,
        reservations: &ReservationTable,
        start_node: &str,
        goal_node: &str,
        start_step: u32,
        agv_id: &str,
        horizon: u32,
    ) -> Option<PlannedPath> {
        self.plan_indexed_idx(
            graph,
            reservations,
            graph.node_index(start_node)?,
            graph.node_index(goal_node)?,
            start_step,
            agv_id,
            horizon,
        )
        .map(|path| path.to_planned_path(graph))
    }

    /// Indexed SIPP using the same label search as the extended entry point.
    #[allow(clippy::too_many_arguments)] // Preserve the public planner call signature.
    pub fn plan_indexed_idx(
        &self,
        graph: &PlannerGraph,
        reservations: &ReservationTable,
        start_idx: u16,
        goal_idx: u16,
        start_step: u32,
        agv_id: &str,
        horizon: u32,
    ) -> Option<IndexedPath> {
        self.plan_indexed_ex(
            graph,
            reservations,
            None,
            start_idx,
            goal_idx,
            start_step,
            agv_id,
            horizon,
            CpsSearchParams {
                gamma: 0.0,
                collect_blockers: false,
                ..CpsSearchParams::default()
            },
        )
        .path
    }

    /// Search work includes label, edge, interval, departure, and congestion scans.
    #[allow(clippy::too_many_arguments)] // Preserve the public planner call signature.
    pub fn plan_indexed_ex(
        &self,
        graph: &PlannerGraph,
        reservations: &ReservationTable,
        field: Option<&SlotCongestionField>,
        start_idx: u16,
        goal_idx: u16,
        start_step: u32,
        agv_id: &str,
        horizon: u32,
        params: CpsSearchParams,
    ) -> CpsSearchResult {
        if usize::from(start_idx) >= graph.node_count()
            || usize::from(goal_idx) >= graph.node_count()
            || start_step >= horizon
            || [
                params.alpha,
                params.beta,
                params.gamma,
                params.lookahead_omega,
            ]
            .iter()
            .any(|weight| !weight.is_finite() || *weight < 0.0)
            || (field.is_some() && params.gamma > 0.0 && i32::try_from(horizon).is_err())
        {
            return CpsSearchResult::default();
        }
        let heuristic = graph.get_heuristics_time_arc(goal_idx);
        let dt = graph.dt_s();
        if !heuristic[usize::from(start_idx)].is_finite() || !dt.is_finite() || dt <= 0.0 {
            return CpsSearchResult::default();
        }
        let mut budget = SearchBudget {
            used: 0,
            limit: if params.max_expansions_override > 0 {
                params.max_expansions_override
            } else {
                self.max_expansions
            },
        };
        let mut intervals: Vec<Option<Vec<Interval>>> = vec![None; graph.node_count()];
        let start_name = graph.node_name(start_idx).expect("validated node index");
        let start_intervals = reservations.safe_intervals_node(
            start_name,
            horizon,
            graph.node_capacity(start_idx),
            Some(agv_id),
        );
        let mut initial_interval = None;
        for (index, interval) in start_intervals.iter().enumerate() {
            if budget.charge().is_none() {
                return CpsSearchResult {
                    expansions: budget.used,
                    ..CpsSearchResult::default()
                };
            }
            if interval.contains_step(i64::from(start_step)) {
                initial_interval = Some(index);
                break;
            }
        }
        intervals[usize::from(start_idx)] = Some(start_intervals);
        let guide = graph.agv_guide(agv_id);
        let mut arena = Vec::new();
        let mut active = Vec::new();
        let mut labels: HashMap<(u16, usize), Vec<usize>> = HashMap::new();
        let mut frontier = BinaryHeap::new();
        if let Some(interval) = initial_interval {
            arena.push(Label {
                node: start_idx,
                interval,
                arrival: start_step,
                cost: 0.0,
                parent: None,
                departure: start_step,
            });
            active.push(true);
            labels.insert((start_idx, interval), vec![0]);
            frontier.push(SearchItem {
                estimate: OrdF64(0.0),
                label: 0,
            });
        }
        let mut goal_label = None;
        'search: while let Some(item) = frontier.pop() {
            if budget.charge().is_none() {
                break;
            }
            if !active[item.label] {
                continue;
            }
            let current = arena[item.label];
            let current_interval = intervals[usize::from(current.node)]
                .as_ref()
                .expect("cached label intervals")[current.interval];
            if current.node == goal_idx {
                if let Some(end) = parking_end(current.arrival, horizon, params) {
                    if i64::from(end) <= current_interval.end {
                        goal_label = Some(item.label);
                        break;
                    }
                }
            }
            let current_name = graph.node_name(current.node).expect("validated node index");
            for edge in graph.out_edges(current.node) {
                if budget.charge().is_none() {
                    break 'search;
                }
                let destination = edge.dst;
                let destination_name = graph.node_name(destination).expect("edge node index");
                if intervals[usize::from(destination)].is_none() {
                    intervals[usize::from(destination)] = Some(reservations.safe_intervals_node(
                        destination_name,
                        horizon,
                        graph.node_capacity(destination),
                        Some(agv_id),
                    ));
                }
                let destination_intervals = intervals[usize::from(destination)]
                    .as_ref()
                    .expect("cached destination intervals");
                for (interval_index, interval) in destination_intervals.iter().enumerate() {
                    if budget.charge().is_none() {
                        break 'search;
                    }
                    let Ok(interval_start) = u32::try_from(interval.start) else {
                        continue;
                    };
                    let Ok(interval_end) = u32::try_from(interval.end) else {
                        continue;
                    };
                    let Ok(current_end) = u32::try_from(current_interval.end) else {
                        continue;
                    };
                    let Some(last_arrival) = interval_end.checked_sub(1) else {
                        continue;
                    };
                    let Some(last_departure) = last_arrival.checked_sub(edge.traversal_steps)
                    else {
                        continue;
                    };
                    let earliest = current
                        .arrival
                        .max(interval_start.saturating_sub(edge.traversal_steps));
                    let Some(current_last) = current_end.checked_sub(1) else {
                        continue;
                    };
                    let latest = current_last.min(last_departure);
                    let mut departures = earliest..=latest;
                    while let Some(departure) = departures.next() {
                        if budget.charge().is_none() {
                            break 'search;
                        }
                        let Some(arrival) = departure.checked_add(edge.traversal_steps) else {
                            continue;
                        };
                        if destination == goal_idx {
                            let Some(end) = parking_end(arrival, horizon, params) else {
                                continue;
                            };
                            if i64::from(end) > interval.end {
                                continue;
                            }
                        }
                        let span =
                            Interval::new_unchecked(i64::from(departure), i64::from(arrival));
                        if !reservations.is_undirected_edge_free(
                            current_name,
                            destination_name,
                            span,
                            edge.physical_capacity,
                            Some(agv_id),
                        ) {
                            continue;
                        }
                        let Some(wait) = wait_cost(
                            current.node,
                            current.arrival,
                            departure,
                            params,
                            field,
                            &mut budget,
                        ) else {
                            break 'search;
                        };
                        let cost = current.cost
                            + wait
                            + params.alpha * f64::from(edge.traversal_steps)
                            + f64::from(graph.edge_penalty_q3(
                                current.node,
                                edge,
                                departure,
                                guide,
                            )) * 0.125;
                        if !cost.is_finite() {
                            continue;
                        }
                        let next = Label {
                            node: destination,
                            interval: interval_index,
                            arrival,
                            cost,
                            parent: Some(item.label),
                            departure,
                        };
                        let candidates = labels.entry((destination, interval_index)).or_default();
                        let mut dominated = false;
                        for &index in candidates.iter() {
                            let Some(substitutes) =
                                dominates(arena[index], next, params, field, &mut budget)
                            else {
                                break 'search;
                            };
                            if substitutes {
                                dominated = true;
                                break;
                            }
                        }
                        if !dominated {
                            let mut retained = Vec::with_capacity(candidates.len() + 1);
                            for &index in candidates.iter() {
                                let Some(substitutes) =
                                    dominates(next, arena[index], params, field, &mut budget)
                                else {
                                    break 'search;
                                };
                                if substitutes {
                                    active[index] = false;
                                } else {
                                    retained.push(index);
                                }
                            }
                            let index = arena.len();
                            retained.push(index);
                            *candidates = retained;
                            arena.push(next);
                            active.push(true);
                            let distance = heuristic[usize::from(destination)];
                            let estimate = cost + params.alpha * (distance / dt).floor();
                            if estimate.is_finite() {
                                frontier.push(SearchItem {
                                    estimate: OrdF64(estimate),
                                    label: index,
                                });
                            }
                        }
                        // With uniform waiting costs, only a future traffic penalty
                        // decrease can make a later feasible departure preferable.
                        if field.is_none() || params.gamma == 0.0 {
                            let cutoff = graph.traffic_cutoff_step;
                            if departure < cutoff
                                && cutoff <= latest
                                && graph.edge_penalty_q3(current.node, edge, cutoff, guide)
                                    < graph.edge_penalty_q3(current.node, edge, departure, guide)
                            {
                                departures = cutoff..=latest;
                            } else {
                                break;
                            }
                        }
                    }
                }
            }
        }
        let path = goal_label.and_then(|index| reconstruct(&arena, index));
        let mut blockers = HashMap::new();
        if path.is_none() && params.collect_blockers {
            let span = Interval::new_unchecked(i64::from(start_step), i64::from(horizon));
            reservations.collect_node_conflicts_into(start_name, span, Some(agv_id), &mut blockers);
            let goal_name = graph.node_name(goal_idx).expect("validated goal index");
            reservations.collect_node_conflicts_into(goal_name, span, Some(agv_id), &mut blockers);
            for edge in graph.out_edges(start_idx) {
                let name = graph.node_name(edge.dst).expect("edge node index");
                reservations.collect_node_conflicts_into(name, span, Some(agv_id), &mut blockers);
                reservations.collect_undirected_edge_conflicts_into(
                    start_name,
                    name,
                    span,
                    Some(agv_id),
                    &mut blockers,
                );
            }
        }
        CpsSearchResult {
            path,
            expansions: budget.used,
            blocker_hits: sort_blocker_hits(blockers),
        }
    }
}
