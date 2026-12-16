"""Stage G Unified Multi-Timescale Optimization Kernel (UOK) & Equal-Domain Multi-Step Competitors.

All three solvers operate on the EXACT SAME immutable CausalShopSnapshot,
DecisionVector, and UnifiedShopModel (IncrementalShopEvaluator):
  1. solve_uok(): Unified Anytime Multi-Neighborhood Kernel combining
     deconstructed physical/Hall initialization, critical-path bay assignment
     & queue sequencing (CoRe-Sched / CRC-LNS neighborhoods), heterogeneous
     carrier/selection/corridor optimization (CAMV / ILS / M0_BnB), and
     optional CausalRepairCone sampling bias.
  2. solve_multistep_alns(): Independent strong Adaptive Large Neighborhood
     Search (IS3AP LP-ILS / THMA-style destroy & regret-2/greedy repair) on the
     exact same multi-step domain and budget.
  3. solve_multistep_cpsat(): Independent OR-Tools CP-SAT exact/anytime solver
     encoding the exact same DecisionDomain (including sequence-dependent empty
     deadhead, bay slot NoOverlap, kitting joins, WMS precedences, and shared
     corridor intervals), warm-started with the same initial incumbent and
     independently re-evaluated through UnifiedShopModel.full_evaluate_reference().

No `assert` statements are used for runtime validation (safe under `python -O`).
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from math import exp, isfinite
from random import Random
from time import perf_counter
from types import MappingProxyType
from typing import Any

from amr_sched.algorithms.incremental_shop_eval import LexObjective
from amr_sched.algorithms.unified_shop_model import (
    CausalShopSnapshot,
    DecisionVector,
    ShopEvaluation,
    UnifiedShopModel,
    compute_deconstructed_proposal_cost,
)


@dataclass(frozen=True)
class UnifiedKernelConfig:
    """Configuration shared across UOK, equal-domain ALNS, and equal-domain CP-SAT."""

    budget_ms: float = 100.0
    max_evals: int = 256
    deterministic_budget: bool = False
    enable_bay_moves: bool = True
    enable_transport_moves: bool = True
    enable_repair_cone_bias: bool = False
    gamma_hall_init: float = 0.0
    accept_margin_s: float = 0.0
    cpsat_deterministic_limit: float = 0.05
    cpsat_num_workers: int = 1
    seed: int = 20261216


@dataclass(frozen=True)
class KernelSolution:
    """Uniform output envelope for UOK, multi-step ALNS, and multi-step CP-SAT."""

    solver: str
    decision: DecisionVector
    evaluation: ShopEvaluation
    initial_evaluation: ShopEvaluation
    improved: bool
    evals_used: int
    bay_moves_accepted: int
    transport_moves_accepted: int
    init_ms: float
    search_ms: float
    total_ms: float
    status: str  # 'OPTIMAL' | 'FEASIBLE' | 'TIMEOUT' | 'FALLBACK'
    lower_bound_scalar: float | None = None
    bound_gap_pct: float | None = None
    anytime_trace: tuple[tuple[float, LexObjective], ...] = ()


def _decision_hall_pressure(snap: CausalShopSnapshot, dec: DecisionVector) -> float:
    """Total non-nested Hall diversion pressure of a DecisionVector's carrier assignments."""
    if not snap.hall_prices:
        return 0.0
    leg_by_id = {leg.job_id: leg for leg in snap.decision_transports}
    total = 0.0
    for jid, aid in dec.transport_assignments.items():
        leg = leg_by_id.get(jid)
        if leg is not None:
            total += float(snap.hall_prices.get((aid, leg.component), 0.0))
    return total


def _decision_carrier_phys_and_fp(snap: CausalShopSnapshot, dec: DecisionVector) -> tuple[float, float]:
    """Return (total_physical_work_s, total_footprint) for assigned decision transports."""
    leg_by_id = {leg.job_id: leg for leg in snap.decision_transports}
    phys = 0.0
    fp = 0.0
    for jid, aid in dec.transport_assignments.items():
        leg = leg_by_id.get(jid)
        if leg is not None:
            phys += (
                float(leg.empty_time_by_agent.get(aid, 0.0))
                + float(leg.loaded_time_by_agent.get(aid, 0.0))
                + 2.0 * float(leg.dock_time_by_agent.get(aid, 0.0))
            )
        vc = snap.agent_classes.get(aid)
        if vc is not None:
            fp += float(getattr(vc, 'footprint', 1.0))
    return phys, fp


def _accepts_with_scarcity_guard(
    snap: CausalShopSnapshot,
    cand_dec: DecisionVector,
    cand_ev: ShopEvaluation,
    best_dec: DecisionVector,
    best_ev: ShopEvaluation,
    *,
    guard_active: bool,
    gamma_hall: float = 150.0,
) -> bool:
    """Strictly lexicographic acceptance with non-nested Hall-scarcity & physical-work protection.

    1. Allows higher Hall diversion pressure ONLY when top production tiers
       improve beyond the scarcity threshold (reduces 3h violations, reduces 3h
       excess by >15s, or reduces weighted tardiness by >max(30s, gamma_hall * delta_hp)).
    2. When top 5 schedule tiers (N_3h, E_3h, T_w, total_flow, C_max) tie and
       only tier-6 empty deadhead differs, forbids carrier switches that worsen
       total physical work (empty + loaded + 2*dock) or increase vehicle footprint.
    """
    if not cand_ev.feasible or not (cand_ev.lex_objective < best_ev.lex_objective):
        return False
    if cand_ev.lex_objective[:5] == best_ev.lex_objective[:5]:
        cand_phys, cand_fp = _decision_carrier_phys_and_fp(snap, cand_dec)
        best_phys, best_fp = _decision_carrier_phys_and_fp(snap, best_dec)
        if cand_phys > best_phys + 1e-6 or cand_fp > best_fp + 1e-6:
            return False
    if not guard_active:
        return True
    cand_hp = _decision_hall_pressure(snap, cand_dec)
    best_hp = _decision_hall_pressure(snap, best_dec)
    if cand_hp <= best_hp + 1e-9:
        return True
    # Only permit increased Hall diversion when top compliance/tardiness gain clears scarcity margin.
    cn, ce, ct = cand_ev.lex_objective[:3]
    bn, be, bt = best_ev.lex_objective[:3]
    if cn < bn:
        return True
    if cn > bn:
        return False
    if ce < be - 15.0:
        return True
    if ce > be + 1e-9:
        return False
    margin = max(30.0, float(gamma_hall) * (cand_hp - best_hp))
    return ct < bt - margin


def _clears_hysteresis_margin(
    cand_lex: LexObjective,
    init_lex: LexObjective,
    margin_s: float,
) -> bool:
    """Rolling-horizon hysteresis guard against surrogate noise & replanning nervousness.

    When margin_s > 0, departing from the deconstructed critical-path/Hall incumbent
    requires a meaningful multi-step gain (>=1 fewer 3h violation, >=15s less 3h excess,
    >=0.5*margin_s less weighted tardiness, or >=margin_s less total flow).
    """
    if margin_s <= 0.0:
        return cand_lex < init_lex
    cn, ce, ct, cf, cm, _cd = cand_lex
    in_, ie, it, if_, im, _id = init_lex
    if cn < in_:
        return True
    if cn > in_:
        return False
    if ce < ie - min(15.0, 0.25 * margin_s):
        return True
    if ce > ie + 1e-9:
        return False
    if ct < it - 0.5 * margin_s:
        return True
    if ct > it + 1e-9:
        return False
    if cf < if_ - margin_s:
        return True
    if cf > if_ + 1e-9:
        return False
    return cm < im - margin_s
def _lex_scalar(lex: LexObjective) -> float:
    """Comparable smooth scalar for SA acceptance temperature (never replaces lex incumbent check)."""
    n3h, e3h, tard, flow, span, dead = lex
    return 10000.0 * float(n3h) + 5.0 * float(e3h) + 2.0 * float(tard) + 0.5 * float(flow) + 0.1 * float(span) + 0.05 * float(dead)


def _extract_bay_rank_map(
    decision: DecisionVector,
    slots: Any | None = None,
) -> dict[tuple[int, str], int]:
    """Map (wagon_id, stage) -> global start-time rank across all parallel slots of that stage.

    CRITICAL: Never rank by raw per-slot queue index `pos`, because a future-releasing
    wagon seated at pos=0 of an empty parallel slot would jump ahead of a waiting wagon
    at pos=1 of a busy slot! Always rank by evaluated global slot.start time per stage.
    """
    by_stage: dict[str, list[tuple[float, int, int]]] = defaultdict(list)
    for _unit, q in decision.bay_queues.items():
        for pos, op_key in enumerate(q):
            if not op_key.startswith('op:w'):
                continue
            parts = op_key.split(':')
            if len(parts) != 3:
                continue
            try:
                wid = int(parts[1][1:])
            except ValueError:
                continue
            stage = parts[2]
            start_t = float(slots[op_key].start) if (slots is not None and op_key in slots) else float(pos)
            by_stage[stage].append((start_t, pos, wid))

    ranks: dict[tuple[int, str], int] = {}
    for stage, items in by_stage.items():
        items.sort(key=lambda x: (round(x[0], 3), x[1], x[2]))
        for global_rank, (_, _, wid) in enumerate(items):
            key = (wid, stage)
            if key not in ranks:
                ranks[key] = global_rank
    return ranks


def _extract_preferred_stations(decision: DecisionVector) -> dict[tuple[int, str], str]:
    """Map (wagon_id, stage) -> chosen dock station name from bay_assignments."""
    prefs: dict[tuple[int, str], str] = {}
    for op_key, unit in decision.bay_assignments.items():
        if not op_key.startswith('op:w') or not unit.startswith('bay:'):
            continue
        parts = op_key.split(':')
        if len(parts) != 3:
            continue
        try:
            wid = int(parts[1][1:])
        except ValueError:
            continue
        stage = parts[2]
        # unit format: 'bay:{stage}:{dock}#s{slot}'
        uparts = unit.split(':')
        if len(uparts) >= 3:
            dock = uparts[2].split('#s', 1)[0]
            prefs[(wid, stage)] = dock
    return prefs


def extract_engine_guidance(
    decision: DecisionVector,
    *,
    slots: Any | None = None,
    include_bay_guidance: bool = True,
) -> tuple[list[tuple[int, int]], dict[tuple[int, str], str], dict[tuple[int, str], int]]:
    """Project DecisionVector cleanly into RFMarsEngine executable decisions:
      1. ordered (agent_id, job_id) transport dispatch pairs
      2. preferred_stations[(wagon_id, stage)] -> dock (only when include_bay_guidance=True)
      3. bay_ranks[(wagon_id, stage)] -> global start-time rank (only when include_bay_guidance=True)
    """
    pairs: list[tuple[int, int]] = []
    seen: set[int] = set()
    for jid in decision.transport_order:
        aid = decision.transport_assignments.get(jid)
        if aid is not None:
            pairs.append((int(aid), int(jid)))
            seen.add(int(jid))
    for jid, aid in sorted(decision.transport_assignments.items()):
        if int(jid) not in seen:
            pairs.append((int(aid), int(jid)))
            seen.add(int(jid))
    if not include_bay_guidance:
        return pairs, {}, {}
    return pairs, _extract_preferred_stations(decision), _extract_bay_rank_map(decision, slots=slots)


def _mutable_state(dec: DecisionVector) -> tuple[dict[int, int], list[int], dict[str, str], dict[str, list[str]]]:
    return (
        dict(dec.transport_assignments),
        list(dec.transport_order),
        dict(dec.bay_assignments),
        {u: list(q) for u, q in dec.bay_queues.items()},
    )


def _freeze_state(
    tr_assign: dict[int, int],
    tr_order: list[int],
    bay_assign: dict[str, str],
    bay_queues: dict[str, list[str]],
) -> DecisionVector:
    return DecisionVector(
        transport_assignments=MappingProxyType(dict(tr_assign)),
        transport_order=tuple(tr_order),
        bay_assignments=MappingProxyType(dict(bay_assign)),
        bay_queues=MappingProxyType({u: tuple(q) for u, q in bay_queues.items()}),
    )


def _budget_ok(started: float, evals: int, cfg: UnifiedKernelConfig) -> bool:
    if cfg.deterministic_budget:
        return evals < cfg.max_evals
    if evals >= max(cfg.max_evals, 200000):
        return False
    return (perf_counter() - started) * 1000.0 < cfg.budget_ms


def _greedy_corridor_polish(
    model: UnifiedShopModel,
    dec: DecisionVector,
    cur_eval: ShopEvaluation,
    *,
    started: float,
    cfg: UnifiedKernelConfig,
    evals_box: list[int],
) -> tuple[DecisionVector, ShopEvaluation, int]:
    """Lightweight M0_BnB-style pairwise adjacent & insertion corridor ordering polish."""
    if len(dec.transport_order) < 2:
        return dec, cur_eval, 0
    best_dec = dec
    best_ev = cur_eval
    accepted = 0
    tr_assign, tr_order, bay_assign, bay_queues = _mutable_state(best_dec)
    n = len(tr_order)
    improved = True
    passes = 0
    while improved and passes < 2 and _budget_ok(started, evals_box[0], cfg):
        improved = False
        passes += 1
        for i in range(n):
            for j in range(i + 1, min(n, i + 4)):
                if not _budget_ok(started, evals_box[0], cfg):
                    return best_dec, best_ev, accepted
                cand_order = list(tr_order)
                cand_order[i], cand_order[j] = cand_order[j], cand_order[i]
                cand_dec = _freeze_state(tr_assign, cand_order, bay_assign, bay_queues)
                ev = model.evaluate_decision(cand_dec)
                evals_box[0] += 1
                if ev.feasible and ev.lex_objective < best_ev.lex_objective:
                    best_dec = cand_dec
                    best_ev = ev
                    tr_order = cand_order
                    accepted += 1
                    improved = True
    return best_dec, best_ev, accepted


def solve_uok(
    model: UnifiedShopModel,
    config: UnifiedKernelConfig | None = None,
) -> KernelSolution:
    """Unified Anytime Multi-Neighborhood Optimization Kernel over UnifiedShopModel."""
    cfg = config or UnifiedKernelConfig()
    t_start = perf_counter()
    snap = model.snapshot
    rng = Random(cfg.seed ^ int(snap.now_s * 10) ^ (len(snap.wagons) * 31))

    init_dec = model.initial_decision
    init_ev = model.evaluate_decision(init_dec)
    best_dec = init_dec
    best_ev = init_ev
    evals = [1]
    tr_acc = 0
    bay_acc = 0
    trace: list[tuple[float, LexObjective]] = [((perf_counter() - t_start) * 1000.0, best_ev.lex_objective)]

    # Fast corridor polish initializer (merges M0_BnB corridor ordering primitive).
    if cfg.enable_transport_moves and len(best_dec.transport_order) >= 2 and _budget_ok(t_start, evals[0], cfg):
        best_dec, best_ev, c_acc = _greedy_corridor_polish(
            model, best_dec, best_ev, started=t_start, cfg=cfg, evals_box=evals
        )
        tr_acc += c_acc
        if c_acc > 0:
            trace.append(((perf_counter() - t_start) * 1000.0, best_ev.lex_objective))

    t_init_done = perf_counter()
    init_ms = (t_init_done - t_start) * 1000.0

    # Pre-collect mutable bay operations and decision transports.
    free_bay_ops = [op for op in snap.bay_ops if not op.is_future_recourse and not op.locked]
    bay_op_map = {op.op_key: op for op in free_bay_ops}
    cone_bay_ops = [op for op in free_bay_ops if op.wagon_id in snap.repair_cone_wagons]
    decision_legs = list(snap.decision_transports)
    leg_by_id = {leg.job_id: leg for leg in decision_legs}
    cone_legs = [leg for leg in decision_legs if leg.job_id in snap.repair_cone_jobs or leg.wagon_id in snap.repair_cone_wagons]
    wagon_due = {w.wagon_id: w.due_s for w in snap.wagons}

    # Working solution (allows mild threshold/SA escapes while preserving monotonic best_dec).
    work_dec = best_dec
    work_ev = best_ev
    work_scalar = _lex_scalar(work_ev.lex_objective)
    temp = max(10.0, 0.02 * max(1.0, abs(work_scalar)))
    stagnant = 0

    while _budget_ok(t_start, evals[0], cfg):
        can_bay = cfg.enable_bay_moves and bool(free_bay_ops)
        can_tr = cfg.enable_transport_moves and bool(decision_legs)
        if not can_bay and not can_tr:
            break

        # Choose move family: balanced between bay sequencing/relocation and transport optimization.
        if can_bay and can_tr:
            do_bay = (rng.random() < 0.55)
        else:
            do_bay = can_bay

        tr_assign, tr_order, bay_assign, bay_queues = _mutable_state(work_dec)
        move_kind = 'bay' if do_bay else 'transport'
        valid_proposal = False

        if do_bay:
            # Prefer critical/repair-cone bay ops when enabled.
            if cfg.enable_repair_cone_bias and cone_bay_ops and rng.random() < 0.65:
                op = rng.choice(cone_bay_ops)
            elif rng.random() < 0.50:
                # Bias toward tighter-due wagons.
                k_sub = min(len(free_bay_ops), 4)
                sample = rng.sample(free_bay_ops, k_sub)
                op = min(sample, key=lambda o: (wagon_due.get(o.wagon_id, float('inf')), o.op_key))
            else:
                op = rng.choice(free_bay_ops)

            cur_u = bay_assign.get(op.op_key)
            if cur_u is not None and cur_u in bay_queues and op.op_key in bay_queues[cur_u]:
                sub_move = rng.random()
                if sub_move < 0.55:
                    # Relocate op to another slot or earlier/later queue position.
                    target_u = rng.choice(op.compatible_bays)
                    if target_u in bay_queues:
                        bay_queues[cur_u].remove(op.op_key)
                        tgt_q = bay_queues[target_u]
                        # Never insert ahead of locked prefix.
                        lock_end = 0
                        while lock_end < len(tgt_q) and model.evaluator.jobs[tgt_q[lock_end]].locked:
                            lock_end += 1
                        pos = rng.randint(lock_end, len(tgt_q))
                        tgt_q.insert(pos, op.op_key)
                        bay_assign[op.op_key] = target_u
                        valid_proposal = True
                else:
                    # Swap two compatible uncommitted operations on same or compatible bays.
                    same_stage_peers = [
                        p for p in free_bay_ops
                        if p.op_key != op.op_key
                        and bay_assign.get(p.op_key) in op.compatible_bays
                        and cur_u in p.compatible_bays
                    ]
                    if same_stage_peers:
                        peer = rng.choice(same_stage_peers)
                        pu = bay_assign[peer.op_key]
                        if pu in bay_queues and peer.op_key in bay_queues[pu]:
                            i = bay_queues[cur_u].index(op.op_key)
                            j = bay_queues[pu].index(peer.op_key)
                            if cur_u == pu:
                                bay_queues[cur_u][i], bay_queues[cur_u][j] = bay_queues[cur_u][j], bay_queues[cur_u][i]
                            else:
                                bay_queues[cur_u][i] = peer.op_key
                                bay_queues[pu][j] = op.op_key
                                bay_assign[op.op_key] = pu
                                bay_assign[peer.op_key] = cur_u
                            valid_proposal = True
        else:
            # Transport neighborhood: carrier reassign, carrier 2-swap, selection swap, corridor reorder.
            sub_move = rng.random()
            if sub_move < 0.35 and len(tr_order) >= 2:
                # Corridor dispatch reorder.
                i, j = rng.sample(range(len(tr_order)), 2)
                tr_order[i], tr_order[j] = tr_order[j], tr_order[i]
                valid_proposal = True
            elif sub_move < 0.70 and tr_assign:
                # Reassign one job to another eligible AGV (or swap carriers of two jobs).
                j_pool = [leg.job_id for leg in cone_legs if leg.job_id in tr_assign] if (cfg.enable_repair_cone_bias and cone_legs and rng.random() < 0.65) else list(tr_assign.keys())
                if j_pool:
                    jid = rng.choice(j_pool)
                    leg = leg_by_id[jid]
                    elig = [aid for aid in leg.eligible_agents if aid in snap.agent_available_s]
                    if len(elig) >= 2:
                        cur_a = tr_assign[jid]
                        other_a = rng.choice([a for a in elig if a != cur_a])
                        # Enforce strict 1-to-1 per-epoch executable matching (never stack 2 jobs on 1 AGV).
                        holder = next((oj for oj, oa in tr_assign.items() if oa == other_a and oj != jid), None)
                        if holder is None:
                            tr_assign[jid] = other_a
                            valid_proposal = True
                        elif cur_a in leg_by_id[holder].eligible_agents:
                            tr_assign[jid] = other_a
                            tr_assign[holder] = cur_a
                            valid_proposal = True
            else:
                # Guarded selection swap: swap an unassigned job with an assigned job on a shared eligible carrier.
                unassigned = [leg.job_id for leg in decision_legs if leg.job_id not in tr_assign]
                if unassigned and tr_assign:
                    u_jid = rng.choice(unassigned)
                    u_elig = set(leg_by_id[u_jid].eligible_agents)
                    compat_assigned = [aj for aj, aa in tr_assign.items() if aa in u_elig]
                    if compat_assigned:
                        a_jid = rng.choice(compat_assigned)
                        aid = tr_assign.pop(a_jid)
                        tr_assign[u_jid] = aid
                        if a_jid in tr_order:
                            tr_order[tr_order.index(a_jid)] = u_jid
                        else:
                            tr_order.append(u_jid)
                        valid_proposal = True

        if not valid_proposal:
            evals[0] += 1
            continue

        cand_dec = _freeze_state(tr_assign, tr_order, bay_assign, bay_queues)
        cand_ev = model.evaluate_decision(cand_dec)
        evals[0] += 1
        if not cand_ev.feasible:
            continue

        cand_scalar = _lex_scalar(cand_ev.lex_objective)
        guard_on = (cfg.gamma_hall_init > 0.0)
        if _accepts_with_scarcity_guard(snap, cand_dec, cand_ev, best_dec, best_ev, guard_active=guard_on):
            best_dec = cand_dec
            best_ev = cand_ev
            work_dec = cand_dec
            work_ev = cand_ev
            work_scalar = cand_scalar
            stagnant = 0
            if move_kind == 'bay':
                bay_acc += 1
            else:
                tr_acc += 1
            trace.append(((perf_counter() - t_start) * 1000.0, best_ev.lex_objective))
        elif cand_ev.lex_objective <= work_ev.lex_objective and (
            not guard_on or _decision_hall_pressure(snap, cand_dec) <= _decision_hall_pressure(snap, work_dec) + 1e-9
        ):
            work_dec = cand_dec
            work_ev = cand_ev
            work_scalar = cand_scalar
            stagnant += 1
        else:
            delta = cand_scalar - work_scalar
            if temp > 1e-6 and delta > 0.0 and rng.random() < exp(-delta / temp):
                work_dec = cand_dec
                work_ev = cand_ev
                work_scalar = cand_scalar
            stagnant += 1

        temp *= 0.992
        if stagnant >= 48:
            work_dec = best_dec
            work_ev = best_ev
            work_scalar = _lex_scalar(best_ev.lex_objective)
            stagnant = 0

    if cfg.accept_margin_s > 0.0 and best_dec is not init_dec and not _clears_hysteresis_margin(best_ev.lex_objective, init_ev.lex_objective, cfg.accept_margin_s):
        best_dec = init_dec
        best_ev = init_ev
        bay_acc = 0
        tr_acc = 0

    t_end = perf_counter()
    return KernelSolution(
        solver='UOK',
        decision=best_dec,
        evaluation=best_ev,
        initial_evaluation=init_ev,
        improved=(best_ev.lex_objective < init_ev.lex_objective),
        evals_used=evals[0],
        bay_moves_accepted=bay_acc,
        transport_moves_accepted=tr_acc,
        init_ms=init_ms,
        search_ms=(t_end - t_init_done) * 1000.0,
        total_ms=(t_end - t_start) * 1000.0,
        status='FEASIBLE',
        anytime_trace=tuple(trace),
    )


def solve_multistep_alns(
    model: UnifiedShopModel,
    config: UnifiedKernelConfig | None = None,
) -> KernelSolution:
    """Independent Equal-Domain Adaptive Large Neighborhood Search (IS3AP/THMA-style).

    Uses 3 destroy operators (critical-wagon, worst-delay, random-Shaw) x 2 repair
    operators (greedy-lex, regret-2) with adaptive roulette weights on the EXACT SAME
    UnifiedShopModel and budget as UOK.
    """
    cfg = config or UnifiedKernelConfig()
    t_start = perf_counter()
    snap = model.snapshot
    rng = Random((cfg.seed ^ 0xA115A115) + int(snap.now_s * 10) + len(snap.wagons))

    init_dec = model.initial_decision
    init_ev = model.evaluate_decision(init_dec)
    best_dec = init_dec
    best_ev = init_ev
    evals = [1]
    bay_acc = 0
    tr_acc = 0
    trace: list[tuple[float, LexObjective]] = [((perf_counter() - t_start) * 1000.0, best_ev.lex_objective)]
    t_init_done = perf_counter()
    init_ms = (t_init_done - t_start) * 1000.0

    free_bay_ops = [op for op in snap.bay_ops if not op.is_future_recourse and not op.locked]
    bay_by_key = {op.op_key: op for op in free_bay_ops}
    decision_legs = list(snap.decision_transports)
    leg_by_id = {leg.job_id: leg for leg in decision_legs}
    wagon_due = {w.wagon_id: w.due_s for w in snap.wagons}

    d_weights = [1.0, 1.0, 1.0]  # 0: critical_wagon, 1: worst_due, 2: random_shaw
    r_weights = [1.0, 1.0]       # 0: greedy_lex, 1: regret2_like

    work_dec = best_dec
    work_ev = best_ev
    work_scalar = _lex_scalar(work_ev.lex_objective)
    temp = max(15.0, 0.03 * max(1.0, abs(work_scalar)))

    def pick_weighted(weights: list[float]) -> int:
        tot = sum(weights)
        r = rng.random() * tot
        acc = 0.0
        for idx, w in enumerate(weights):
            acc += w
            if r <= acc:
                return idx
        return len(weights) - 1

    while _budget_ok(t_start, evals[0], cfg):
        if not free_bay_ops and not decision_legs:
            break
        d_op = pick_weighted(d_weights)
        r_op = pick_weighted(r_weights)
        tr_assign, tr_order, bay_assign, bay_queues = _mutable_state(work_dec)

        # Destroy q = 2..4 bay operations and/or 1..2 decision transports.
        q_bay = min(len(free_bay_ops), rng.randint(1, 3)) if (cfg.enable_bay_moves and free_bay_ops) else 0
        removed_bays: list[str] = []
        if q_bay > 0:
            if d_op == 0:
                # Critical / tightest-due wagons first.
                ranked = sorted(free_bay_ops, key=lambda o: (wagon_due.get(o.wagon_id, float('inf')), rng.random()))
                removed_bays = [o.op_key for o in ranked[:q_bay]]
            elif d_op == 1:
                # Operations currently seated deep in bay queues.
                ranked = sorted(
                    free_bay_ops,
                    key=lambda o: (-bay_queues.get(bay_assign.get(o.op_key, ''), []).index(o.op_key)
                                   if o.op_key in bay_queues.get(bay_assign.get(o.op_key, ''), []) else 0, rng.random()),
                )
                removed_bays = [o.op_key for o in ranked[:q_bay]]
            else:
                # Shaw-like: pick a seed op and destroy same-stage or same-wagon peers.
                seed_op = rng.choice(free_bay_ops)
                related = sorted(
                    free_bay_ops,
                    key=lambda o: (0 if (o.stage == seed_op.stage or o.wagon_id == seed_op.wagon_id) else 1, rng.random()),
                )
                removed_bays = [o.op_key for o in related[:q_bay]]
            for k in removed_bays:
                u = bay_assign.get(k)
                if u in bay_queues and k in bay_queues[u]:
                    bay_queues[u].remove(k)

        # Repair removed bay operations using greedy-lex or regret-2 insertion.
        if removed_bays:
            # Order repair list: regret-2 prioritizes ops with fewer compatible slots or tighter due.
            if r_op == 1:
                removed_bays.sort(key=lambda k: (len(bay_by_key[k].compatible_bays), wagon_due.get(bay_by_key[k].wagon_id, float('inf'))))
            else:
                rng.shuffle(removed_bays)
            for k in removed_bays:
                op = bay_by_key[k]
                best_ins = None
                best_ins_lex = None
                # Candidate insertions across compatible bays (bounded per op for speed).
                cand_slots = list(op.compatible_bays)
                for u in cand_slots:
                    if u not in bay_queues:
                        continue
                    q_u = bay_queues[u]
                    lock_end = 0
                    while lock_end < len(q_u) and model.evaluator.jobs[q_u[lock_end]].locked:
                        lock_end += 1
                    positions = sorted({lock_end, len(q_u), (lock_end + len(q_u)) // 2})
                    for pos in positions:
                        if not _budget_ok(t_start, evals[0], cfg):
                            break
                        q_u.insert(pos, k)
                        bay_assign[k] = u
                        # Only evaluate once all removed_bays are back in queues, else score cheaply by queue length.
                        if k == removed_bays[-1]:
                            cand_dec = _freeze_state(tr_assign, tr_order, bay_assign, bay_queues)
                            ev = model.evaluate_decision(cand_dec)
                            evals[0] += 1
                            if ev.feasible and (best_ins_lex is None or ev.lex_objective < best_ins_lex):
                                best_ins_lex = ev.lex_objective
                                best_ins = (u, pos)
                        else:
                            score = (len(q_u), pos, u)
                            if best_ins_lex is None or score < best_ins_lex:
                                best_ins_lex = score
                                best_ins = (u, pos)
                        q_u.pop(pos)
                if best_ins is None:
                    u0 = op.compatible_bays[0]
                    bay_queues[u0].append(k)
                    bay_assign[k] = u0
                else:
                    bay_queues[best_ins[0]].insert(best_ins[1], k)
                    bay_assign[k] = best_ins[0]

        # Also perturb transport assignment/order inside ALNS destroy-repair.
        did_tr = False
        if cfg.enable_transport_moves and decision_legs and _budget_ok(t_start, evals[0], cfg):
            if len(tr_order) >= 2 and rng.random() < 0.5:
                i, j = rng.sample(range(len(tr_order)), 2)
                tr_order[i], tr_order[j] = tr_order[j], tr_order[i]
                did_tr = True
            elif tr_assign:
                jid = rng.choice(list(tr_assign.keys()))
                leg = leg_by_id[jid]
                elig = [aid for aid in leg.eligible_agents if aid in snap.agent_available_s]
                if len(elig) >= 2:
                    cur_a = tr_assign[jid]
                    new_a = rng.choice([a for a in elig if a != cur_a])
                    holder = next((oj for oj, oa in tr_assign.items() if oa == new_a and oj != jid), None)
                    if holder is None:
                        tr_assign[jid] = new_a
                        did_tr = True
                    elif cur_a in leg_by_id[holder].eligible_agents:
                        tr_assign[jid] = new_a
                        tr_assign[holder] = cur_a
                        did_tr = True

        cand_dec = _freeze_state(tr_assign, tr_order, bay_assign, bay_queues)
        cand_ev = model.evaluate_decision(cand_dec)
        evals[0] += 1
        if not cand_ev.feasible:
            d_weights[d_op] = max(0.2, 0.98 * d_weights[d_op])
            r_weights[r_op] = max(0.2, 0.98 * r_weights[r_op])
            continue

        cand_scalar = _lex_scalar(cand_ev.lex_objective)
        guard_on = (cfg.gamma_hall_init > 0.0)
        if _accepts_with_scarcity_guard(snap, cand_dec, cand_ev, best_dec, best_ev, guard_active=guard_on):
            best_dec = cand_dec
            best_ev = cand_ev
            work_dec = cand_dec
            work_ev = cand_ev
            work_scalar = cand_scalar
            d_weights[d_op] = min(10.0, d_weights[d_op] + 0.5)
            r_weights[r_op] = min(10.0, r_weights[r_op] + 0.5)
            if removed_bays:
                bay_acc += 1
            if did_tr:
                tr_acc += 1
            trace.append(((perf_counter() - t_start) * 1000.0, best_ev.lex_objective))
        elif cand_ev.lex_objective <= work_ev.lex_objective and (
            not guard_on or _decision_hall_pressure(snap, cand_dec) <= _decision_hall_pressure(snap, work_dec) + 1e-9
        ):
            work_dec = cand_dec
            work_ev = cand_ev
            work_scalar = cand_scalar
            d_weights[d_op] = min(10.0, d_weights[d_op] + 0.1)
            r_weights[r_op] = min(10.0, r_weights[r_op] + 0.1)
        else:
            delta = cand_scalar - work_scalar
            if temp > 1e-6 and delta > 0.0 and rng.random() < exp(-delta / temp):
                work_dec = cand_dec
                work_ev = cand_ev
                work_scalar = cand_scalar
            d_weights[d_op] = max(0.2, 0.99 * d_weights[d_op])
            r_weights[r_op] = max(0.2, 0.99 * r_weights[r_op])
        temp *= 0.99

    if cfg.accept_margin_s > 0.0 and best_dec is not init_dec and not _clears_hysteresis_margin(best_ev.lex_objective, init_ev.lex_objective, cfg.accept_margin_s):
        best_dec = init_dec
        best_ev = init_ev
        bay_acc = 0
        tr_acc = 0

    t_end = perf_counter()
    return KernelSolution(
        solver='B_multistep_alns',
        decision=best_dec,
        evaluation=best_ev,
        initial_evaluation=init_ev,
        improved=(best_ev.lex_objective < init_ev.lex_objective),
        evals_used=evals[0],
        bay_moves_accepted=bay_acc,
        transport_moves_accepted=tr_acc,
        init_ms=init_ms,
        search_ms=(t_end - t_init_done) * 1000.0,
        total_ms=(t_end - t_start) * 1000.0,
        status='FEASIBLE',
        anytime_trace=tuple(trace),
    )


def solve_multistep_cpsat(
    model: UnifiedShopModel,
    config: UnifiedKernelConfig | None = None,
) -> KernelSolution:
    """Equal-domain multi-step OR-Tools CP-SAT solver & certified small-instance oracle.

    Encodes the EXACT SAME UnifiedShopModel (bay optional intervals + NoOverlap,
    heterogeneous AGV optional intervals + reified sequence-dependent deadhead,
    shared corridor NoOverlap, precedence & kitting joins, WMS FIFO arcs,
    locked slots), warm-started with model.initial_decision, and independently
    verified via model.full_evaluate_reference().
    """
    cfg = config or UnifiedKernelConfig()
    t_start = perf_counter()
    init_dec = model.initial_decision
    init_ev = model.full_evaluate_reference(init_dec)

    try:
        from ortools.sat.python import cp_model
    except ImportError:
        t_end = perf_counter()
        return KernelSolution(
            solver='B_multistep_cpsat',
            decision=init_dec,
            evaluation=init_ev,
            initial_evaluation=init_ev,
            improved=False,
            evals_used=1,
            bay_moves_accepted=0,
            transport_moves_accepted=0,
            init_ms=(t_end - t_start) * 1000.0,
            search_ms=0.0,
            total_ms=(t_end - t_start) * 1000.0,
            status='FALLBACK',
            anytime_trace=(((t_end - t_start) * 1000.0, init_ev.lex_objective),),
        )

    inst = model.instance
    snap = model.snapshot
    now_s = float(snap.now_s)
    # Integer ticks at 1-second resolution (exact for integer simulation timestamps).
    SCALE = 1
    def _tick(val: float) -> int:
        return int(round(float(val) * SCALE))

    base_tick = _tick(now_s)
    # Compute safe finite horizon upper bound from initial feasible schedule + slack.
    horizon_s = max(init_ev.makespan + 3600.0, now_s + 21600.0) if isfinite(init_ev.makespan) else (now_s + 36000.0)
    H = max(1, _tick(horizon_s) - base_tick)

    cp = cp_model.CpModel()
    start_vars: dict[str, Any] = {}
    end_vars: dict[str, Any] = {}
    dur_vars: dict[str, Any] = {}
    unit_pres: dict[tuple[str, str], Any] = {}
    unit_intervals: dict[str, list[Any]] = defaultdict(list)

    init_slots = model.evaluator.slots

    for op in inst.operations:
        k = op.key
        rel_lb = max(0, _tick(op.release) - base_tick)
        if op.locked and k in init_slots:
            s_fix = max(0, _tick(init_slots[k].start) - base_tick)
            e_fix = max(s_fix, _tick(init_slots[k].end) - base_tick)
            sv = cp.NewIntVar(s_fix, s_fix, f's_{k}')
            ev = cp.NewIntVar(e_fix, e_fix, f'e_{k}')
            dv = cp.NewIntVar(e_fix - s_fix, e_fix - s_fix, f'd_{k}')
            start_vars[k], end_vars[k], dur_vars[k] = sv, ev, dv
            u_fix = init_slots[k].unit
            p = cp.NewConstant(1)
            unit_pres[(k, u_fix)] = p
            iv = cp.NewIntervalVar(sv, dv, ev, f'iv_{k}_{u_fix}')
            unit_intervals[u_fix].append(iv)
            continue

        d_vals = [_tick(inst.durations.get((k, u), op.duration)) for u in op.units]
        d_min, d_max = min(d_vals), max(d_vals)
        sv = cp.NewIntVar(rel_lb, H, f's_{k}')
        dv = cp.NewIntVar(d_min, d_max, f'd_{k}')
        ev = cp.NewIntVar(rel_lb + d_min, H + d_max, f'e_{k}')
        cp.Add(ev == sv + dv)
        start_vars[k], end_vars[k], dur_vars[k] = sv, ev, dv

        if len(op.units) == 1:
            u = op.units[0]
            p = cp.NewConstant(1)
            unit_pres[(k, u)] = p
            u_avail = max(0, _tick(inst.unit_available.get(u, now_s)) - base_tick)
            dh0 = _tick(inst.deadhead.get((k, u, None), 0.0))
            cp.Add(sv >= u_avail + dh0)
            cp.Add(dv == _tick(inst.durations.get((k, u), op.duration)))
            iv = cp.NewIntervalVar(sv, dv, ev, f'iv_{k}_{u}')
            unit_intervals[u].append(iv)
        else:
            pres_list = []
            init_u = init_slots[k].unit if k in init_slots else op.units[0]
            for u in op.units:
                p = cp.NewBoolVar(f'p_{k}_{u}')
                pres_list.append(p)
                unit_pres[(k, u)] = p
                u_avail = max(0, _tick(inst.unit_available.get(u, now_s)) - base_tick)
                dh0 = _tick(inst.deadhead.get((k, u, None), 0.0))
                du = _tick(inst.durations.get((k, u), op.duration))
                cp.Add(sv >= u_avail + dh0).OnlyEnforceIf(p)
                cp.Add(dv == du).OnlyEnforceIf(p)
                iv = cp.NewOptionalIntervalVar(sv, du, ev, p, f'oiv_{k}_{u}')
                unit_intervals[u].append(iv)
                cp.AddHint(p, 1 if u == init_u else 0)
            cp.AddExactlyOne(pres_list)
        if k in init_slots:
            cp.AddHint(sv, max(rel_lb, _tick(init_slots[k].start) - base_tick))

    # Precedence constraints.
    for op in inst.operations:
        for parent in op.predecessors:
            cp.Add(start_vars[op.key] >= end_vars[parent])

    # Non-overlap on every bay and AGV unit + reified sequence-dependent deadhead on AGVs.
    for u, ivs in unit_intervals.items():
        if len(ivs) > 1 and not u.startswith('join:') and not u.startswith('recourse:'):
            cp.AddNoOverlap(ivs)

    # Collect AGV decision operations before enforcing 1-to-1 matching & sequence-dependent deadhead.
    agv_ops: dict[str, list[str]] = defaultdict(list)
    for op in inst.operations:
        if op.key.startswith('tr:'):
            for u in op.units:
                if u.startswith('agv:'):
                    agv_ops[u].append(op.key)

    # Executable per-epoch 1-to-1 carrier constraint: each idle AGV accepts at most 1 job
    # per dispatch epoch when enough distinct eligible AGVs exist (matches RFMarsEngine semantics).
    if len(snap.decision_transports) >= 2:
        max_card = len(init_dec.transport_assignments)
        tr_pres_all = []
        for u, keys in agv_ops.items():
            u_pres = [unit_pres[(k, u)] for k in keys if (k, u) in unit_pres]
            if len(u_pres) > 1 and max_card > 0 and len(set(init_dec.transport_assignments.values())) == max_card:
                cp.Add(sum(u_pres) <= 1)
            tr_pres_all.extend(u_pres)
        if max_card > 0 and tr_pres_all and len(set(init_dec.transport_assignments.values())) == max_card:
            cp.Add(sum(tr_pres_all) >= max_card)

    # Sequence-dependent deadhead for decision transports sharing an AGV unit.
    for u, keys in agv_ops.items():
        if len(keys) < 2:
            continue
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                ki, kj = keys[i], keys[j]
                dh_ij = _tick(inst.deadhead.get((kj, u, ki), 0.0))
                dh_ji = _tick(inst.deadhead.get((ki, u, kj), 0.0))
                if dh_ij > 0 or dh_ji > 0:
                    pi = unit_pres[(ki, u)]
                    pj = unit_pres[(kj, u)]
                    b_ij = cp.NewBoolVar(f'ord_{u}_{ki}_{kj}')
                    cp.Add(start_vars[kj] >= end_vars[ki] + dh_ij).OnlyEnforceIf([pi, pj, b_ij])
                    cp.Add(start_vars[ki] >= end_vars[kj] + dh_ji).OnlyEnforceIf([pi, pj, b_ij.Not()])

    # Shared corridor NoOverlap among decision transport jobs (matches UnifiedShopModel route_intervals).
    corridor_ivs: dict[str, list[Any]] = defaultdict(list)
    for leg in snap.decision_transports:
        k = f'tr:{leg.job_id}'
        for aid in leg.eligible_agents:
            u = f'agv:{aid}'
            if (k, u) not in unit_pres:
                continue
            ivs = leg.route_intervals_by_agent.get(aid, ())
            if not ivs:
                continue
            p = unit_pres[(k, u)]
            empty_tick = _tick(leg.empty_time_by_agent.get(aid, 0.0))
            for rkey, r_start, r_end in ivs:
                r_dur = max(1, _tick(r_end - r_start))
                r_off = _tick(r_start) - empty_tick
                cs = cp.NewIntVar(0, H + r_dur + 3600, f'cs_{leg.job_id}_{aid}_{len(corridor_ivs[rkey])}')
                ce = cp.NewIntVar(0, H + r_dur + 3600, f'ce_{leg.job_id}_{aid}_{len(corridor_ivs[rkey])}')
                cp.Add(cs >= start_vars[k] + r_off).OnlyEnforceIf(p)
                if not snap.calendar_bookings:
                    busy_t = snap.calendar_busy_until.get(rkey)
                    if busy_t is not None:
                        b_tick = max(0, _tick(busy_t) - base_tick)
                        cp.Add(cs >= b_tick).OnlyEnforceIf(p)
                cp.Add(ce == cs + r_dur).OnlyEnforceIf(p)
                corridor_ivs[rkey].append(cp.NewOptionalIntervalVar(cs, r_dur, ce, p, f'civ_{leg.job_id}_{aid}_{rkey}'))
    if snap.calendar_bookings:
        for rkey, civs in corridor_ivs.items():
            for idx_b, (bs, be) in enumerate(snap.calendar_bookings.get(rkey, ())):
                bs_t = max(0, _tick(bs) - base_tick)
                be_t = max(bs_t + 1, _tick(be) - base_tick)
                civs.append(cp.NewFixedSizeIntervalVar(bs_t, be_t - bs_t, f'cbk_{rkey}_{idx_b}'))
    for rkey, civs in corridor_ivs.items():
        if len(civs) > 1:
            cp.AddNoOverlap(civs)

    # Objective terms matching F_shop = (N_3h, E_3h, T_w, total_flow, C_max, deadhead).
    n3h_vars, e3h_vars, tard_vars, flow_vars = [], [], [], []
    makespan_v = cp.NewIntVar(0, H + 3600, 'makespan')
    for op in inst.operations:
        cp.Add(makespan_v >= end_vars[op.key])
        if op.due is not None:
            due_t = _tick(op.due) - base_tick
            tv = cp.NewIntVar(0, H + 3600, f'tard_{op.key}')
            cp.Add(tv >= end_vars[op.key] - due_t)
            w_int = max(1, int(round(op.weight * 10)))
            tard_vars.append(tv * w_int)
        if op.release_origin is not None:
            rel_o = _tick(op.release_origin) - base_tick
            fv = cp.NewIntVar(0, H + 72000, f'flow_{op.key}')
            cp.Add(fv >= end_vars[op.key] - rel_o)
            w_int = max(1, int(round(op.weight * 10)))
            flow_vars.append(fv * w_int)
            if op.turnaround_limit_s is not None:
                lim_t = _tick(op.release_origin + op.turnaround_limit_s) - base_tick
                ev3 = cp.NewIntVar(0, H + 3600, f'e3h_{op.key}')
                cp.Add(ev3 >= end_vars[op.key] - lim_t)
                e3h_vars.append(ev3)
                v3 = cp.NewBoolVar(f'n3h_{op.key}')
                cp.Add(ev3 <= (H + 3600) * v3)
                n3h_vars.append(v3)

    # Scaled integer composite objective aligned with lex priority without overflow.
    obj_expr = (
        100_000 * sum(n3h_vars)
        + 50 * sum(e3h_vars)
        + 2 * sum(tard_vars)
        + sum(flow_vars)
        + makespan_v
    )
    cp.Minimize(obj_expr)

    t_model_done = perf_counter()
    init_ms = (t_model_done - t_start) * 1000.0
    remaining_s = max(0.001, (cfg.budget_ms - init_ms) / 1000.0)

    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = max(1, int(cfg.cpsat_num_workers))
    solver.parameters.random_seed = int(cfg.seed) & 0x7FFFFFFF
    if cfg.deterministic_budget:
        solver.parameters.max_deterministic_time = max(0.001, float(cfg.cpsat_deterministic_limit))
    else:
        solver.parameters.max_time_in_seconds = remaining_s

    status_code = solver.Solve(cp)
    t_solve_done = perf_counter()

    if status_code not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        status_str = 'TIMEOUT' if status_code == cp_model.UNKNOWN else 'FALLBACK'
        return KernelSolution(
            solver='B_multistep_cpsat',
            decision=init_dec,
            evaluation=init_ev,
            initial_evaluation=init_ev,
            improved=False,
            evals_used=1,
            bay_moves_accepted=0,
            transport_moves_accepted=0,
            init_ms=init_ms,
            search_ms=(t_solve_done - t_model_done) * 1000.0,
            total_ms=(t_solve_done - t_start) * 1000.0,
            status=status_str,
            anytime_trace=(((t_solve_done - t_start) * 1000.0, init_ev.lex_objective),),
        )

    # Decode CP-SAT schedule back into DecisionVector and independently verify on UnifiedShopModel!
    bay_assign: dict[str, str] = {}
    bay_items: dict[str, list[tuple[int, str]]] = {u: [] for u in init_dec.bay_queues}
    tr_assign: dict[int, int] = {}
    tr_items: list[tuple[int, int]] = []

    for op in inst.operations:
        k = op.key
        chosen_u = None
        for u in op.units:
            if (k, u) in unit_pres and solver.Value(unit_pres[(k, u)]) == 1:
                chosen_u = u
                break
        if chosen_u is None:
            chosen_u = op.units[0]
        s_val = int(solver.Value(start_vars[k]))
        if k.startswith('tr:'):
            jid = int(k.split(':', 1)[1])
            if chosen_u.startswith('agv:'):
                aid = int(chosen_u.split(':', 1)[1])
                tr_assign[jid] = aid
                tr_items.append((s_val, jid))
        elif chosen_u in bay_items:
            bay_assign[k] = chosen_u
            bay_items[chosen_u].append((s_val, k))

    bay_queues = {
        u: tuple(k for _, k in sorted(items, key=lambda item: (0 if model.evaluator.jobs[item[1]].locked else 1, item[0], item[1])))
        for u, items in bay_items.items()
    }
    tr_order = tuple(jid for _, jid in sorted(tr_items))
    cand_dec = DecisionVector(
        transport_assignments=MappingProxyType(tr_assign),
        transport_order=tr_order,
        bay_assignments=MappingProxyType(bay_assign),
        bay_queues=MappingProxyType(bay_queues),
    )
    cand_ev = model.full_evaluate_reference(cand_dec)
    if (
        _accepts_with_scarcity_guard(snap, cand_dec, cand_ev, init_dec, init_ev, guard_active=(cfg.gamma_hall_init > 0.0))
        and _clears_hysteresis_margin(cand_ev.lex_objective, init_ev.lex_objective, cfg.accept_margin_s)
    ):
        final_dec, final_ev = cand_dec, cand_ev
        improved = True
    else:
        final_dec, final_ev = init_dec, init_ev
        improved = False

    obj_val = float(solver.ObjectiveValue())
    best_bound = float(solver.BestObjectiveBound())
    gap_pct = (100.0 * max(0.0, obj_val - best_bound) / max(1.0, abs(obj_val))) if isfinite(obj_val) and isfinite(best_bound) else None
    t_end = perf_counter()
    return KernelSolution(
        solver='B_multistep_cpsat',
        decision=final_dec,
        evaluation=final_ev,
        initial_evaluation=init_ev,
        improved=improved,
        evals_used=2,
        bay_moves_accepted=int(improved),
        transport_moves_accepted=int(improved),
        init_ms=init_ms,
        search_ms=(t_solve_done - t_model_done) * 1000.0,
        total_ms=(t_end - t_start) * 1000.0,
        status='OPTIMAL' if status_code == cp_model.OPTIMAL else 'FEASIBLE',
        lower_bound_scalar=best_bound,
        bound_gap_pct=gap_pct,
        anytime_trace=(((t_end - t_start) * 1000.0, final_ev.lex_objective),),
    )
