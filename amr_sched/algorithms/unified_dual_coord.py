"""Stage C+D mathematical core: damped dual pricing, exact lexicographic joint matching,
aligned bay scoring, and non-degenerate fast CVCR commitment-aware transaction gating.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from heapq import heappop, heappush
from math import exp, isfinite
from time import perf_counter_ns
from types import MappingProxyType
from typing import Any

from amr_sched.cvcr.commitment import TIER_UNCOMMITTED


@dataclass(frozen=True)
class DualPriceConfig:
    bin_s: int = 30
    horizon_s: int = 1800
    u_target: float = 0.70
    decay: float = 0.15
    alpha: float = 0.25
    excess_weight: float = 0.70
    max_price: float = 2.0


@dataclass(frozen=True)
class DualPriceField:
    epoch_s: int
    prices: Mapping[tuple[str, int], float]
    metrics: Mapping[str, float]

    def __post_init__(self):
        object.__setattr__(self, 'prices', MappingProxyType(dict(self.prices)))
        object.__setattr__(self, 'metrics', MappingProxyType(dict(self.metrics)))

    def __deepcopy__(self, memo):
        return self


def _bin_start(t_s: float, bin_s: int) -> int:
    return bin_s * (int(t_s) // bin_s)


def update_dual_prices(
    prev_field: DualPriceField | None,
    bookings: Mapping[str, Sequence[tuple[float, float, Any]]],
    excess_demand_s: Mapping[tuple[str, int], float],
    *,
    now_s: float,
    cfg: DualPriceConfig = DualPriceConfig(),
) -> DualPriceField:
    """Projected damped dual update anchored to absolute simulation-time bins.

    s_{r,k} = max(0, u_{r,k} - u_target) + excess_weight * q_{r,k} / (1 + q_{r,k})
    lambda'_{r,k} = clip((1 - decay) * lambda_{r,k} + alpha * s_{r,k}, 0, max_price)
    """
    bin_s = int(cfg.bin_s)
    window_start = _bin_start(now_s, bin_s)
    window_end = window_start + int(cfg.horizon_s)
    active: dict[tuple[str, int], float] = {}
    for resource, rows in bookings.items():
        if not rows:
            continue
        rkey = str(resource)
        for entry in rows:
            start = float(entry[0])
            end = float(entry[1])
            if end <= now_s or start >= window_end or end <= start:
                continue
            clipped_start = max(start, float(window_start))
            clipped_end = min(end, float(window_end))
            k = _bin_start(clipped_start, bin_s)
            while k < clipped_end:
                if k + bin_s > now_s and k < window_end:
                    overlap = max(0.0, min(clipped_end, k + bin_s) - max(clipped_start, k))
                    if overlap > 0.0:
                        key = (rkey, k)
                        active[key] = min(float(bin_s), active.get(key, 0.0) + overlap)
                k += bin_s

    demand: dict[tuple[str, int], float] = {}
    for (resource, k), value in excess_demand_s.items():
        val = float(value)
        if val > 0.0 and k + bin_s > now_s and k < window_end:
            demand[(str(resource), int(k))] = val

    previous = {} if prev_field is None else prev_field.prices
    keys = set(previous) | set(active) | set(demand)
    prices: dict[tuple[str, int], float] = {}
    clipped = 0
    delta = 0.0
    for resource, k in sorted(keys):
        if k + bin_s <= now_s or k >= window_end:
            continue
        occ = active.get((resource, k), 0.0)
        dem = demand.get((resource, k), 0.0)
        utilization = min(1.0, occ / float(bin_s))
        q = dem / float(bin_s)
        signal = max(0.0, utilization - cfg.u_target) + cfg.excess_weight * (q / (1.0 + q))
        old_p = float(previous.get((resource, k), 0.0))
        raw = max(0.0, (1.0 - cfg.decay) * old_p + cfg.alpha * signal)
        price = min(cfg.max_price, raw)
        if raw > cfg.max_price:
            clipped += 1
        delta += abs(price - old_p)
        if price >= 1e-6 or occ > 0.0 or dem > 0.0:
            prices[(resource, k)] = price

    values = tuple(prices.values())
    metrics = {
        'active_bins': float(len(prices)),
        'max_price': max(values, default=0.0),
        'mean_price': (sum(values) / len(values)) if values else 0.0,
        'clipped_bins': float(clipped),
        'price_l1_delta': delta,
        'nonzero_excess_bins': float(sum(v > 0.0 for v in demand.values())),
    }
    return DualPriceField(int(now_s), prices, metrics)


def traversal_congestion_toll(
    step_resources: Sequence[tuple[float, float, Sequence[str]]],
    price_field: DualPriceField | None,
    *,
    cap_s: float,
    bin_s: int = 30,
) -> tuple[float, bool]:
    """Integrate exact overlap seconds per (resource, abs_bin_start); cap at ``cap_s``."""
    if price_field is None or not price_field.prices or cap_s <= 0.0:
        return (0.0, False)
    prices = price_field.prices
    total = 0.0
    for start, end, resources in step_resources:
        if end <= start or not resources:
            continue
        k = _bin_start(start, bin_s)
        while k < end:
            overlap = max(0.0, min(end, k + bin_s) - max(start, k))
            if overlap > 0.0:
                for resource in resources:
                    p = prices.get((resource, k))
                    if p:
                        total += overlap * p
            k += bin_s
    return (min(cap_s, total), total > cap_s)


@dataclass(frozen=True)
class UnifiedCoordConfig:
    d50_s: float = 180.0
    e_max_ratio: float = 0.25
    r_max_ratio: float = 0.50
    disp_total_ratio: float = 1.0
    disp_trip_ratio: float = 0.50
    aged_threshold_s: float = 420.0
    slack_scale_s: float = 1800.0
    bay_price_weight: float = 0.20
    tx_epsilon_s: float = 1.0
    repair_eval_budget: int = 256
    cpsat_time_limit_s: float = 0.005
    cpsat_deterministic_limit: float = 0.01
    price_cfg: DualPriceConfig = DualPriceConfig()

    @property
    def e_max_s(self) -> float:
        return self.e_max_ratio * self.d50_s

    @property
    def r_max_s(self) -> float:
        return self.r_max_ratio * self.d50_s

    @property
    def disp_total_s(self) -> float:
        return self.disp_total_ratio * self.d50_s

    @property
    def disp_trip_s(self) -> float:
        return self.disp_trip_ratio * self.d50_s


def _clip01(value: float) -> float:
    return min(1.0, max(0.0, float(value)))


def compute_marginal_production_value(ctx: Mapping[str, Any], *, cfg: UnifiedCoordConfig = UnifiedCoordConfig()) -> float:
    """Strictly causal bounded marginal production-value index rho_j(t) in [0, R_max]."""
    slack = float(ctx.get('slack_s', ctx.get('due_date_slack_s', 0.0)))
    weight = float(ctx.get('tardiness_weight', 1.0))
    z = max(-30.0, min(30.0, slack / max(1.0, float(cfg.slack_scale_s))))
    urgency_sig = 1.0 / (1.0 + exp(z))
    if ctx.get('is_asrs_replenish', False):
        score = _clip01(float(ctx.get('blocked_wagon_urgency', 0.0)) + 0.25 * float(bool(ctx.get('dest_starving'))))
    else:
        w_norm = _clip01(weight / 3.0)
        score = 0.50 * w_norm * urgency_sig
        score += 0.25 * float(bool(ctx.get('on_critical_branch') or ctx.get('last_missing_kitting_branch')))
        score += 0.15 * _clip01(ctx.get('origin_pressure', 0.0))
        score += 0.10 * float(bool(ctx.get('dest_starving')))
        score = _clip01(score)
    return min(cfg.r_max_s, max(0.0, score * cfg.r_max_s))


def score_bay_queue_wagon(
    ctx: Mapping[str, Any],
    *,
    downstream_congestion_s: float = 0.0,
    enable_pricing: bool = False,
    cfg: UnifiedCoordConfig = UnifiedCoordConfig(),
) -> tuple[float, float, int]:
    """Aligned bay-sequencing sort key (lower wins).

    Identical unpriced scoring is shared by B_seq_strong and C_joint_no_price
    (``enable_pricing=False``) so pricing effects are cleanly isolated.
    """
    weight = max(1.0, float(ctx['tardiness_weight']))
    rem = max(0.0, float(ctx['remaining_machine_path_s']))
    crit = 1.0 if ctx.get('on_critical_branch') else 0.0
    kitting = 1.0 if ctx.get('last_missing_kitting_branch') else 0.0
    primary = float(ctx['due_date_slack_s']) / weight - 0.15 * rem * (0.5 * crit + 0.5 * kitting)
    if enable_pricing:
        primary += cfg.bay_price_weight * max(0.0, float(downstream_congestion_s))
    return (primary, float(ctx['due_s']), int(ctx['wagon_id']))


@dataclass(frozen=True)
class JointMatchEdge:
    agent_id: int
    job_id: int
    self_cost_s: float
    empty_travel_s: float
    congestion_toll_s: float = 0.0
    production_relief_s: float = 0.0
    job_age_s: float = 0.0
    job_released_s: float = 0.0
    action_loss_s: float = 0.0
    action_saving_s: float = 0.0


@dataclass(frozen=True)
class JointMatchOutcome:
    selected: dict[int, int]
    reference: dict[int, int]
    cardinality: int
    aged_matched: int
    selection_competition: bool
    assignment_changed: bool
    displacement_fallback: bool
    solve_ms: float
    action_changed_assignment: bool = False
    mandatory_jobs: frozenset[int] = frozenset()


def _max_cardinality(edges: Sequence[JointMatchEdge]) -> int:
    adj: dict[int, list[int]] = {}
    for edge in edges:
        adj.setdefault(edge.agent_id, []).append(edge.job_id)
    for jobs in adj.values():
        jobs.sort()
    match: dict[int, int] = {}

    def visit(agent: int, seen: set[int]) -> bool:
        for job in adj.get(agent, ()):
            if job in seen:
                continue
            seen.add(job)
            if job not in match or visit(match[job], seen):
                match[job] = agent
                return True
        return False

    for agent in sorted(adj):
        visit(agent, set())
    return len(match)


def _min_cost_max_flow_exact(
    edges: Sequence[JointMatchEdge],
    target: int,
    costs: Mapping[tuple[int, int], float],
    mandatory: frozenset[int] = frozenset(),
) -> tuple[dict[int, int], int]:
    """Exact min-cost matching of size ``target`` saturating all ``mandatory`` jobs.

    Uses Dijkstra + Johnson potentials (SSP) over exact arbitrary-precision
    integer micro-second costs (1e-6 s resolution) so reduced costs are
    mathematically exact non-negative integers with zero floating-point
    cancellation or infinite-loop risk.
    """
    if target <= 0 or not edges:
        return {}, 0
    agents = sorted({e.agent_id for e in edges})
    jobs = sorted({e.job_id for e in edges})
    ai = {a: i + 1 for i, a in enumerate(agents)}
    base = 1 + len(agents)
    ji = {j: base + i for i, j in enumerate(jobs)}
    sink = base + len(jobs)
    n_nodes = sink + 1
    graph: list[list[list[Any]]] = [[] for _ in range(n_nodes)]

    def add(u: int, v: int, cap: int, cost: int, payload: tuple[int, int] | None = None) -> None:
        graph[u].append([v, len(graph[v]), cap, cost, payload])
        graph[v].append([u, len(graph[u]) - 1, 0, -cost, None])

    scale = 1_000_000
    raw_ints = {pair: round(float(val) * scale) for pair, val in costs.items()}
    min_c = min(raw_ints.values(), default=0)
    shifted = {pair: val - min_c for pair, val in raw_ints.items()}
    max_shifted = max(shifted.values(), default=0)
    # Exact arbitrary-precision integer dominating any sum of ``target`` shifted assignment costs.
    non_mandatory_offset = (1 + target * (max_shifted + 1)) if mandatory else 0

    for a in agents:
        add(0, ai[a], 1, 0)
    for e in sorted(edges, key=lambda x: (x.agent_id, x.job_id)):
        add(ai[e.agent_id], ji[e.job_id], 1, shifted[(e.agent_id, e.job_id)], (e.agent_id, e.job_id))
    for j in jobs:
        sink_cost = 0 if (not mandatory or j in mandatory) else non_mandatory_offset
        add(ji[j], sink, 1, sink_cost)

    potential = [0] * n_nodes
    flow = 0
    while flow < target:
        dist: list[int | None] = [None] * n_nodes
        prev: list[tuple[int, int] | None] = [None] * n_nodes
        dist[0] = 0
        heap: list[tuple[int, int]] = [(0, 0)]
        while heap:
            d, u = heappop(heap)
            du = dist[u]
            if du is None or d != du:
                continue
            pu = potential[u]
            for ix, arc in enumerate(graph[u]):
                v, _, cap, cost, _ = arc
                if cap <= 0:
                    continue
                rc = cost + pu - potential[v]
                if rc < 0:
                    raise RuntimeError(f'exact integer SSP invariant violated: rc={rc}')
                nd = d + rc
                dv = dist[v]
                if dv is None or nd < dv:
                    dist[v] = nd
                    prev[v] = (u, ix)
                    heappush(heap, (nd, v))
        if prev[sink] is None:
            break
        for v, d in enumerate(dist):
            if d is not None:
                potential[v] += d
        v = sink
        while v != 0:
            step = prev[v]
            if step is None:
                break
            u, ix = step
            arc = graph[u][ix]
            arc[2] -= 1
            graph[v][arc[1]][2] += 1
            v = u
        flow += 1

    selected: dict[int, int] = {}
    for a in agents:
        for arc in graph[ai[a]]:
            if arc[4] is not None and arc[2] == 0:
                selected[arc[4][0]] = arc[4][1]
    return selected, flow


def solve_lexicographic_joint_match(
    edges: Sequence[JointMatchEdge],
    *,
    cfg: UnifiedCoordConfig = UnifiedCoordConfig(),
    enable_pricing: bool = True,
    enable_relief: bool = True,
    enable_action_loss: bool = False,
) -> JointMatchOutcome:
    """Solve 5-level lexicographic joint matching with explicit anti-deadhead displacement guard."""
    started = perf_counter_ns()
    edges = tuple(edges)
    if not edges:
        return JointMatchOutcome({}, {}, 0, 0, False, False, False, (perf_counter_ns() - started) / 1e6)

    edge_by_pair = {(e.agent_id, e.job_id): e for e in edges}
    unique_jobs = {e.job_id for e in edges}
    min_empty_by_job: dict[int, float] = {}
    for e in edges:
        prev_m = min_empty_by_job.get(e.job_id)
        if prev_m is None or e.empty_travel_s < prev_m:
            min_empty_by_job[e.job_id] = e.empty_travel_s
    cardinality = _max_cardinality(edges)
    selection_competition = len(unique_jobs) > cardinality

    # Lexicographic levels 2 & 3: build maximal matchable oldest-first aged subset A*.
    # By bipartite matching matroid extension, any matchable subset A* of size <= K is
    # extendable to a maximum-cardinality matching of size K.
    aged_info: dict[int, tuple[float, float]] = {}
    for e in edges:
        if e.job_age_s >= cfg.aged_threshold_s:
            cur = aged_info.get(e.job_id)
            if cur is None or (e.job_age_s, -e.job_released_s) > (cur[0], -cur[1]):
                aged_info[e.job_id] = (e.job_age_s, e.job_released_s)
    aged_ordered = sorted(aged_info, key=lambda j: (-aged_info[j][0], aged_info[j][1], j))

    mandatory: set[int] = set()
    for job_id in aged_ordered:
        if len(mandatory) >= cardinality:
            break
        candidate = mandatory | {job_id}
        cand_edges = tuple(e for e in edges if e.job_id in candidate)
        if _max_cardinality(cand_edges) == len(candidate):
            mandatory = candidate

    mand_frozen = frozenset(mandatory)

    def solve(cost_fn) -> dict[int, int]:
        vals = {pair: float(cost_fn(e)) for pair, e in edge_by_pair.items()}
        selected_map, flow = _min_cost_max_flow_exact(edges, cardinality, vals, mand_frozen)
        if flow != cardinality or not mand_frozen.issubset(selected_map.values()):
            raise RuntimeError('lexicographic joint matching violated cardinality or mandatory aged invariant')
        return selected_map

    reference = solve(lambda e: e.self_cost_s)
    action_changed = False
    if not enable_pricing and not enable_relief and not enable_action_loss:
        selected = dict(reference)
        fallback = False
    else:
        selected = solve(
            lambda e: e.self_cost_s
            + (e.congestion_toll_s if enable_pricing else 0.0)
            + (e.action_loss_s if enable_action_loss else 0.0)
            - (e.action_saving_s if enable_action_loss else 0.0)
            - (e.production_relief_s if enable_relief else 0.0)
        )
        d0_vals = [edge_by_pair[(a, j)].empty_travel_s for a, j in reference.items()]
        d_vals = [edge_by_pair[(a, j)].empty_travel_s for a, j in selected.items()]
        d0_sum = sum(d0_vals)
        d_sum = sum(d_vals)
        if enable_action_loss:
            ref_empty_by_job = {j: edge_by_pair[(a, j)].empty_travel_s for a, j in reference.items()}
            trip_viol = any(
                edge_by_pair[(a, j)].empty_travel_s > max(min_empty_by_job[j], ref_empty_by_job.get(j, 0.0)) + cfg.disp_trip_s + 1e-9
                for a, j in selected.items()
            )
            fallback = (d_sum > d0_sum + cfg.disp_total_s + 1e-9) or trip_viol
        else:
            d0_max = max(d0_vals, default=0.0)
            d_max = max(d_vals, default=0.0)
            fallback = (d_sum > d0_sum + cfg.disp_total_s + 1e-9) or (d_max > d0_max + cfg.disp_trip_s + 1e-9)
        if fallback:
            selected = dict(reference)
        elif enable_action_loss:
            # Measure assignment change exclusively on the SAME selected job set (Astra #1).
            sel_jobs = frozenset(selected.values())
            same_job_edges = tuple(e for e in edges if e.job_id in sel_jobs)
            same_job_vals = {
                (e.agent_id, e.job_id): float(
                    e.self_cost_s + (e.congestion_toll_s if enable_pricing else 0.0)
                )
                for e in same_job_edges
            }
            no_act_same_jobs, _ = _min_cost_max_flow_exact(
                same_job_edges, cardinality, same_job_vals, sel_jobs,
            )
            action_changed = (selected != no_act_same_jobs)

    return JointMatchOutcome(
        selected=selected,
        reference=reference,
        cardinality=cardinality,
        aged_matched=len(mand_frozen),
        selection_competition=selection_competition,
        assignment_changed=(selected != reference),
        displacement_fallback=fallback,
        solve_ms=(perf_counter_ns() - started) / 1e6,
        action_changed_assignment=action_changed,
        mandatory_jobs=mand_frozen,
    )


def evaluate_batch_surrogate(
    ordered_pairs: Sequence[tuple[int, int]],
    job_meta: Mapping[int, Mapping[str, Any]],
    self_costs: Mapping[tuple[int, int], float],
    tolls: Mapping[tuple[int, int], float],
    *,
    now_s: float,
    enable_pricing: bool = True,
    cohort_jobs: Sequence[int] | None = None,
    defer_penalty_s: float = 180.0,
) -> float:
    """Position-dependent frozen-state surrogate F_t(P) over a common job cohort.

    Evaluates both selected jobs (using position-dependent shared-resource slot
    delays) and any unselected jobs in ``cohort_jobs`` (using a causal deferred
    start estimate ``now_s + defer_penalty_s``) so changing *which* jobs are
    selected is compared on an identical job cohort without selection bias.
    """
    slot_ready: dict[str, float] = {}
    selected_jobs: set[int] = set()
    total = 0.0
    max_self = 0.0
    for idx, pair in enumerate(ordered_pairs):
        jid = pair[1]
        selected_jobs.add(jid)
        meta = job_meta[jid]
        keys = tuple(meta.get('shared_keys', ()))
        delay = max(0.0, max((slot_ready.get(k, now_s) for k in keys), default=now_s) - now_s)
        hold = max(0.0, float(meta.get('service_hold_s', 0.0)))
        for key in keys:
            slot_ready[key] = max(slot_ready.get(key, now_s), now_s + delay) + hold
        sc = float(self_costs[pair])
        if sc > max_self:
            max_self = sc
        completion = now_s + delay + sc + float(meta.get('remaining_s', 0.0))
        weight = max(1.0, float(meta.get('weight', 1.0)))
        due_s = float(meta.get('due_s', now_s))
        slack = due_s - completion
        z = max(-30.0, min(30.0, slack / 1800.0))
        urgency = 1.0 / (1.0 + exp(z))
        crit_boost = 1.35 if meta.get('critical', False) else 1.0
        total += weight * max(0.0, completion - due_s)
        # Smooth weighted slack-erosion + exposure penalty for shared-corridor serialization delay.
        total += (0.15 + 0.50 * weight * urgency * crit_boost) * delay + 0.05 * weight * urgency * float(idx)
        if enable_pricing:
            total += float(tolls.get(pair, 0.0))
    if cohort_jobs:
        eff_defer = max(float(defer_penalty_s), max_self)
        for jid in cohort_jobs:
            if jid in selected_jobs:
                continue
            meta = job_meta[jid]
            min_sc = float(meta.get('min_self_cost_s', 0.0))
            completion = now_s + eff_defer + min_sc + float(meta.get('remaining_s', 0.0))
            weight = max(1.0, float(meta.get('weight', 1.0)))
            due_s = float(meta.get('due_s', now_s))
            total += weight * max(0.0, completion - due_s)
            total += 0.15 * eff_defer
    return total


@dataclass(frozen=True)
class FastTxReceipt:
    accepted: bool
    reason: str
    f_incumbent: float = 0.0
    f_candidate: float = 0.0


def _lookup_agent(engine: Any, aid: int) -> Any | None:
    agents = engine.agents
    if isinstance(agents, Mapping):
        return agents.get(aid)
    if isinstance(aid, int) and 0 <= aid < len(agents):
        agent = agents[aid]
        if agent.id == aid:
            return agent
    for agent in agents:
        if agent.id == aid:
            return agent
    return None


def validate_and_commit_fast_tx(
    engine: Any,
    incumbent_pairs: Sequence[tuple[int, int]],
    candidate_pairs: Sequence[tuple[int, int]],
    *,
    snapshot_epoch: int,
    snapshot_tick: float,
    frontier_digest: str,
    job_meta: Mapping[int, Mapping[str, Any]],
    self_costs: Mapping[tuple[int, int], float],
    tolls: Mapping[tuple[int, int], float],
    enable_pricing: bool = True,
    epsilon: float = 1.0,
    surrogate_fn: Any | None = None,
    defer_commit_tracking: bool = False,
) -> FastTxReceipt:
    """O(|P|) commitment-aware candidate validation & execution-tracked gate.

    Truthful local properties enforced:
    1. Commitment invariance (no TIER_EXECUTING_HARD / TIER_IRREVOCABLE touch)
    2. Snapshot consistency (epoch, tick, and execution_frontier_digest revalidated)
    3. Hard admissibility/feasibility preservation on touched pairs
    4. Strict local surrogate descent F_t(P') - F_t(P) < -epsilon
    5. Bounded linear gate complexity O(|P|) excluding upstream routing.

    When ``defer_commit_tracking=True`` (authoritative runtime path), this function
    records ``proposal_validated`` at gate acceptance and defers ``assignment_committed``
    and ``execution_changed`` until ``finalize_fast_tx_execution`` observes actual
    ``_assign()`` state mutations.
    """
    stats = engine._unified_tx_stats
    stats['tx_attempted'] = int(stats.get('tx_attempted', 0)) + 1
    started_ns = perf_counter_ns()

    def _record_latency() -> None:
        stats.setdefault('tx_latencies_ms', []).append((perf_counter_ns() - started_ns) / 1e6)

    def _reject(reason: str, f_inc: float = 0.0, f_cand: float = 0.0) -> FastTxReceipt:
        key = f'tx_rejected_{reason}'
        stats[key] = int(stats.get(key, 0)) + 1
        _record_latency()
        return FastTxReceipt(False, reason, f_inc, f_cand)

    if snapshot_epoch != engine.calendar.epoch:
        return _reject('stale_epoch')
    if snapshot_tick != engine.now:
        return _reject('stale_tick')
    from amr_sched.unified_runtime.cvcr_bridge import execution_frontier_digest
    if frontier_digest != execution_frontier_digest(engine):
        return _reject('frontier_drift')
    inc_tuple = tuple(incumbent_pairs)
    cand_tuple = tuple(candidate_pairs)
    if cand_tuple == inc_tuple:
        return _reject('noop')

    unavailable = engine._fleet_unavailable
    paused = engine._joint_guidance.paused_carriers if engine._joint_guidance is not None else frozenset()
    for pairs in (inc_tuple, cand_tuple):
        jobs_seen: set[int] = set()
        agents_seen: set[int] = set()
        for aid, jid in pairs:
            if jid in jobs_seen or aid in agents_seen:
                return _reject('infeasible_candidate')
            jobs_seen.add(jid)
            agents_seen.add(aid)
            job = engine.pending.get(jid)
            agent = _lookup_agent(engine, aid)
            if job is None or agent is None:
                return _reject('infeasible_candidate')
            if job.released_s > engine.now or engine.commitment_guard.job_tier(engine, job) != TIER_UNCOMMITTED:
                return _reject('hard_tier_violation')
            if (aid not in engine.idle or aid in unavailable or aid in paused
                    or not agent.vehicle.permits(job.component, job.payload)):
                return _reject('infeasible_candidate')

    if surrogate_fn is not None:
        f_inc = float(surrogate_fn(inc_tuple))
        f_cand = float(surrogate_fn(cand_tuple))
    else:
        cohort = tuple(sorted({jid for _, jid in inc_tuple} | {jid for _, jid in cand_tuple}))
        f_inc = evaluate_batch_surrogate(
            inc_tuple, job_meta, self_costs, tolls, now_s=float(engine.now),
            enable_pricing=enable_pricing, cohort_jobs=cohort,
        )
        f_cand = evaluate_batch_surrogate(
            cand_tuple, job_meta, self_costs, tolls, now_s=float(engine.now),
            enable_pricing=enable_pricing, cohort_jobs=cohort,
        )
    if not (f_cand - f_inc < -float(epsilon)):
        return _reject('no_surrogate_improvement', f_inc, f_cand)
    if engine.calendar.epoch != snapshot_epoch:
        return _reject('stale_epoch', f_inc, f_cand)

    stats['proposal_validated'] = int(stats.get('proposal_validated', 0)) + 1
    if not defer_commit_tracking:
        # Legacy direct-call v1 compatibility (synthetic unit tests without _assign loop).
        stats['tx_committed'] = int(stats.get('tx_committed', 0)) + 1
        stats['tx_executable_changed'] = int(stats.get('tx_executable_changed', 0)) + 1
    _record_latency()
    return FastTxReceipt(True, 'accepted', f_inc, f_cand)


def finalize_fast_tx_execution(
    engine: Any,
    *,
    validated: bool,
    incumbent_pairs: Sequence[tuple[int, int]],
    proposed_pairs: Sequence[tuple[int, int]],
    committed_pairs: Sequence[tuple[int, int]],
    failed_pairs: Sequence[tuple[int, int]],
    unattempted_pairs: Sequence[tuple[int, int]] = (),
) -> dict[str, int]:
    """Record v2 post-``_assign()`` execution-tracked CVCR lifecycle counters.

    Enforces exact request denominator accounting:
        assignment_attempted == assignment_committed + assignment_failed_after_validation
    and separates intentional execution changes from failure-induced deviations.
    """
    stats = engine._unified_tx_stats
    if not validated:
        return {}
    inc_t = tuple(incumbent_pairs)
    prop_t = tuple(proposed_pairs)
    comm_t = tuple(committed_pairs)
    fail_t = tuple(failed_pairs)
    unatt_t = tuple(unattempted_pairs)
    n_comm = len(comm_t)
    n_fail = len(fail_t)
    n_att = n_comm + n_fail
    n_unatt = len(unatt_t)

    stats['batch_attempted'] = int(stats.get('batch_attempted', 0)) + 1
    stats['assignment_attempted'] = int(stats.get('assignment_attempted', 0)) + n_att
    stats['assignment_committed'] = int(stats.get('assignment_committed', 0)) + n_comm
    stats['assignment_failed_after_validation'] = int(stats.get('assignment_failed_after_validation', 0)) + n_fail
    stats['assignment_unattempted'] = int(stats.get('assignment_unattempted', 0)) + n_unatt

    if n_comm == len(prop_t) and n_comm > 0 and n_fail == 0 and n_unatt == 0:
        stats['batch_fully_committed'] = int(stats.get('batch_fully_committed', 0)) + 1
        stats['batch_any_committed'] = int(stats.get('batch_any_committed', 0)) + 1
    elif n_comm > 0:
        stats['batch_partial_commit'] = int(stats.get('batch_partial_commit', 0)) + 1
        stats['batch_any_committed'] = int(stats.get('batch_any_committed', 0)) + 1
    else:
        stats['batch_zero_committed'] = int(stats.get('batch_zero_committed', 0)) + 1

    # Sync legacy v1 counters honestly: count as committed only when >= 1 request actually committed.
    if n_comm > 0:
        stats['tx_committed'] = int(stats.get('tx_committed', 0)) + 1

    # Compare actual committed sequence against executable incumbent; distinguish failure-induced drift.
    intended_changed = (n_comm > 0) and (comm_t != inc_t[:len(comm_t)] or (n_fail == 0 and comm_t != inc_t))
    failure_induced = (n_fail > 0) and (comm_t != prop_t)
    if n_comm > 0 and comm_t != inc_t:
        stats['execution_changed'] = int(stats.get('execution_changed', 0)) + 1
        stats['tx_executable_changed'] = int(stats.get('tx_executable_changed', 0)) + 1
        if failure_induced and not intended_changed:
            stats['execution_changed_by_failure'] = int(stats.get('execution_changed_by_failure', 0)) + 1
    elif failure_induced:
        stats['execution_changed_by_failure'] = int(stats.get('execution_changed_by_failure', 0)) + 1

    return {
        'assignment_attempted': n_att,
        'assignment_committed': n_comm,
        'assignment_failed_after_validation': n_fail,
        'assignment_unattempted': n_unatt,
    }
