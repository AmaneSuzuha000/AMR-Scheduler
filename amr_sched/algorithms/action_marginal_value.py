"""Causal wagon-DAG action valuation and frozen-universe batch objectives."""
from dataclasses import dataclass
from math import exp
from types import MappingProxyType
from typing import Any, Mapping, Sequence

AUXILIARY_JOB_KINDS = frozenset({
    "asrs_replenish",
    "asrs_fixture_return",
    "asrs_consumable",
    "finished_putaway",
})


def is_auxiliary_job_meta(meta: Mapping[str, Any]) -> bool:
    """Return True for driver-owned auxiliary supply/putaway jobs without a wagon DAG."""
    return meta.get("kind") in AUXILIARY_JOB_KINDS or bool(meta.get("is_asrs_replenish", False))


@dataclass(frozen=True)
class ActionMarginalConfig:
    act_max_s: float = 120.0
    beta_tard: float = 0.60
    beta_slack: float = 0.35
    beta_kit: float = 0.25
    beta_starve: float = 0.15
    beta_asrs: float = 0.50
    slack_scale_s: float = 1800.0
    defer_penalty_s: float = 180.0
    delay_weight: float = 0.10
    self_cost_weight: float = 0.05
    dag_slack_weight: float = 0.35


@dataclass(frozen=True)
class WagonResidualDag:
    wagon_id: int
    due_s: float
    tardiness_weight: float
    nested_blocks: bool
    final_assembly_rem_s: float
    branch_rem_s: Mapping[str, float]
    branch_returned: frozenset[str]
    branch_ready_s: Mapping[str, float]
    ref_urgency: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "branch_rem_s", MappingProxyType(dict(self.branch_rem_s)))
        object.__setattr__(self, "branch_ready_s", MappingProxyType(dict(self.branch_ready_s)))
        object.__setattr__(self, "branch_returned", frozenset(self.branch_returned))


def causal_urgency(slack_s: float, slack_scale_s: float = 1800.0) -> float:
    z = max(-30.0, min(30.0, float(slack_s) / max(1.0, float(slack_scale_s))))
    return 1.0 / (1.0 + exp(z))


def evaluate_wagon_dag_completion(dag: WagonResidualDag, stage_deliveries: Mapping[str, float], now_s: float) -> float:
    def r(key: str) -> float:
        return max(now_s, float(dag.branch_ready_s.get(key, now_s)), float(stage_deliveries.get(key, now_s)))

    def p(key: str) -> float:
        return max(0.0, float(dag.branch_rem_s.get(key, 0.0)))

    if dag.nested_blocks:
        if 'bogie' in dag.branch_returned:
            t_bogie = now_s
        else:
            p_td = p('bogie_disassemble')
            t_td = max(now_s, r('bogie_disassemble')) + p_td if p_td > 0.0 else max(now_s, r('bogie_disassemble'))
            p_core = p('bogie_core')
            t_core = max(t_td, r('bogie_core')) + p_core if p_core > 0.0 else max(t_td, r('bogie_core'))
            if 'wheelset' in dag.branch_returned:
                t_wheel = now_s
            else:
                t_wheel = max(t_td, r('wheelset')) + p('wheelset')
            t_bogie = max(t_core, t_wheel, r('bogie_reassemble'), r('bogie')) + p('bogie_reassemble')
        t_coupler = now_s if 'coupler' in dag.branch_returned else max(now_s, r('coupler')) + p('coupler')
        t_brake = now_s if 'brake' in dag.branch_returned else max(now_s, r('brake')) + p('brake')
        t_valve = now_s if 'brake_valve' in dag.branch_returned else max(now_s, r('brake_valve')) + p('brake_valve')
        return max(t_bogie, t_coupler, t_brake, t_valve, r('assembly')) + max(0.0, float(dag.final_assembly_rem_s))
    times = {b: now_s if b in dag.branch_returned else max(now_s, r(b)) + p(b)
             for b in ('bogie', 'wheelset', 'coupler', 'brake', 'brake_valve')}
    return max(*times.values(), r('assembly')) + max(0.0, float(dag.final_assembly_rem_s))


def compute_action_marginal_loss(dag: WagonResidualDag | None, *, stage_key: str, physical_delivery_s: float, min_physical_delivery_s: float, now_s: float, last_missing_kitting: bool = False, dest_starving: bool = False, is_asrs_replenish: bool = False, held_weight: float = 1.0, held_urgency: float = 0.0, cfg: ActionMarginalConfig = ActionMarginalConfig()) -> tuple[float, bool]:
    delta_tau = max(0.0, float(physical_delivery_s) - float(min_physical_delivery_s))
    if is_asrs_replenish or dag is None:
        raw = cfg.beta_asrs * max(1.0, float(held_weight)) * max(0.0, float(held_urgency)) * delta_tau + (cfg.beta_starve * delta_tau if dest_starving else 0.0)
        return min(cfg.act_max_s, max(0.0, raw)), raw > cfg.act_max_s
    tau_aj = now_s + float(physical_delivery_s)
    tau_star = now_s + float(min_physical_delivery_s)
    c_aj = evaluate_wagon_dag_completion(dag, {stage_key: tau_aj}, now_s)
    c_star = evaluate_wagon_dag_completion(dag, {stage_key: tau_star}, now_s)
    delta_c = max(0.0, c_aj - c_star)
    d = min(max(0.0, max(0.0, c_aj - dag.due_s) - max(0.0, c_star - dag.due_s)), delta_c)
    e = max(0.0, delta_c - d)
    w = max(1.0, float(dag.tardiness_weight))
    raw = w * (cfg.beta_tard * d + cfg.beta_slack * dag.ref_urgency * e) + cfg.beta_kit * float(bool(last_missing_kitting)) * e + cfg.beta_starve * float(bool(dest_starving)) * delta_tau
    return min(cfg.act_max_s, max(0.0, raw)), raw > cfg.act_max_s


def compute_action_marginal_saving(dag: WagonResidualDag | None, *, stage_key: str, physical_delivery_s: float, ref_slow_delivery_s: float, now_s: float, last_missing_kitting: bool = False, dest_starving: bool = False, is_asrs_replenish: bool = False, held_weight: float = 1.0, held_urgency: float = 0.0, cfg: ActionMarginalConfig = ActionMarginalConfig()) -> tuple[float, bool]:
    """Non-negative marginal production saving from assigning faster carrier ``a`` vs slowest admissible carrier.

    Subtracted from matching edge cost (``c_self - rho_j - saving_{a,j}``) so it has the exact
    same carrier-assignment gradient on any fixed job set as ``+loss_{a,j}`` while NEVER
    penalizing a critical job into being dropped under selection competition.
    """
    return compute_action_marginal_loss(
        dag,
        stage_key=stage_key,
        physical_delivery_s=ref_slow_delivery_s,
        min_physical_delivery_s=physical_delivery_s,
        now_s=now_s,
        last_missing_kitting=last_missing_kitting,
        dest_starving=dest_starving,
        is_asrs_replenish=is_asrs_replenish,
        held_weight=held_weight,
        held_urgency=held_urgency,
        cfg=cfg,
    )


def compute_kitting_complementarity(dag: WagonResidualDag, delivery_a: Mapping[str, float], delivery_b: Mapping[str, float], *, baseline_deliveries: Mapping[str, float], now_s: float) -> float:
    c_base = evaluate_wagon_dag_completion(dag, baseline_deliveries, now_s)
    c_a = evaluate_wagon_dag_completion(dag, {**baseline_deliveries, **delivery_a}, now_s)
    c_b = evaluate_wagon_dag_completion(dag, {**baseline_deliveries, **delivery_b}, now_s)
    c_ab = evaluate_wagon_dag_completion(dag, {**baseline_deliveries, **delivery_a, **delivery_b}, now_s)
    return (c_base - c_ab) - ((c_base - c_a) + (c_base - c_b))


def build_route_intervals(step_resources: Sequence[tuple[float, float, Sequence[str]]], now_s: float, *, origin_key: str, dest_key: str, total_duration_s: float, bay_hold_s: float = 15.0) -> tuple[tuple[str, float, float], ...]:
    spans: dict[str, tuple[float, float]] = {}
    for enter, leave, resources in step_resources:
        for key in resources:
            lo, hi = spans.get(key, (float(enter) - now_s, float(leave) - now_s))
            spans[key] = (min(lo, float(enter) - now_s), max(hi, float(leave) - now_s))
    def add(key: str, enter: float, leave: float) -> None:
        if key in spans:
            old = spans[key]
            spans[key] = (min(old[0], enter), max(old[1], leave))
        else:
            spans[key] = (enter, leave)
    add(origin_key, 0.0, min(bay_hold_s, max(1.0, total_duration_s)))
    add(dest_key, max(0.0, total_duration_s - bay_hold_s), max(1.0, total_duration_s))
    return tuple((key, *spans[key]) for key in sorted(spans))


def evaluate_dag_batch_objective(ordered_pairs: Sequence[tuple[int, int]], *, job_meta: Mapping[int, Mapping[str, Any]], wagon_dags: Mapping[int, WagonResidualDag], self_costs: Mapping[tuple[int, int], float], pair_intervals: Mapping[tuple[int, int], Sequence[tuple[str, float, float]]], universe_jobs: Sequence[int], now_s: float, defer_s: float | None = None, cfg: ActionMarginalConfig = ActionMarginalConfig()) -> float:
    ready: dict[str, float] = {}
    job_delivery: dict[int, float] = {}
    reg_cost = 0.0
    selected = set()
    for aid, jid in ordered_pairs:
        intervals = pair_intervals.get((aid, jid), ())
        delay = 0.0
        for key, enter, _ in intervals:
            delay = max(delay, ready.get(key, now_s) - now_s - enter)
        delay = max(0.0, delay)
        for key, _, leave in intervals:
            end = now_s + delay + leave
            if end > ready.get(key, now_s):
                ready[key] = end
        sc = float(self_costs[(aid, jid)])
        job_delivery[jid] = now_s + delay + sc
        reg_cost += cfg.delay_weight * delay + cfg.self_cost_weight * sc
        selected.add(jid)
    eff_defer = cfg.defer_penalty_s if defer_s is None else float(defer_s)
    for jid in universe_jobs:
        if jid not in selected:
            job_delivery[jid] = now_s + eff_defer + float(job_meta[jid].get('min_self_cost_s', 0.0))
            reg_cost += cfg.delay_weight * eff_defer
    deliveries: dict[int, dict[str, float]] = {}
    for jid in universe_jobs:
        meta = job_meta[jid]
        if is_auxiliary_job_meta(meta):
            continue
        wid, stage = int(meta['wagon_id']), str(meta['stage_key'])
        target = deliveries.setdefault(wid, {})
        target[stage] = max(target.get(stage, float('-inf')), job_delivery[jid])
    total = 0.0
    for wid in sorted(wagon_dags):
        dag = wagon_dags[wid]
        completion = evaluate_wagon_dag_completion(dag, deliveries.get(wid, {}), now_s)
        weight = max(1.0, float(dag.tardiness_weight))
        tard = max(0.0, completion - dag.due_s)
        pre_tard = max(0.0, min(completion, dag.due_s) - now_s)
        total += weight * tard + cfg.dag_slack_weight * weight * dag.ref_urgency * pre_tard
    for jid in universe_jobs:
        meta = job_meta[jid]
        if is_auxiliary_job_meta(meta):
            total += cfg.beta_asrs * max(1.0, float(meta.get('weight', 1.0))) * float(meta.get('held_urgency', 0.0)) * max(0.0, job_delivery[jid] - now_s)
    return total + reg_cost
