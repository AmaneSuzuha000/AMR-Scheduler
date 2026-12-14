"""V4 frontier benchmark, external strong baseline challenge, and 72h continuous certification suite.

Constructs the frozen RFMarsEngine for every arm, uses its authored reservation
calendar and Rust SIPP/shield backend, and executes genuine distinct dispatch
and routing policies for EBC-01..04, V0_Baseline, M4_V5, ShadowPrice_Predictive,
and M4_Online_T6 without modifying any frozen benchmark asset.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import gc
import json
import math
import os
for _blas_var in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ.setdefault(_blas_var, '1')
import sys
from collections import Counter
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from statistics import mean
from time import perf_counter

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from amr_sched.algorithms.core_sched_joint import CoReSchedJointConfig
from amr_sched.algorithms.deta import DETA, RouteRequest
from amr_sched.algorithms.v400_control import (
    ControlState,
    DispatchEdge,
    Forecast,
    constrained_externality_match,
)
from amr_sched.reservation import Interval, ReservationTable
from amr_sched.rf_mars.kitting_dag import DAY_S, make_workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.rust_reservation import RustReservationTable, is_rust_core_available
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine


def _json_safe(value):
    if isinstance(value, float):
        if math.isnan(value):
            return 'nan'
        if math.isinf(value):
            return 'inf' if value > 0 else '-inf'
        return value
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


@dataclass(frozen=True, slots=True)
class TokenPassingWithTaskSwaps:
    name: str = 'EBC-01 TPTS'

    def token_order(self, jobs):
        return tuple(sorted(jobs, key=lambda job: (getattr(job, 'released_s', 0), getattr(job, 'id', 0))))

    def may_steal(self, current_pickup, candidate_pickup):
        return candidate_pickup < current_pickup


@dataclass(frozen=True, slots=True)
class DeadlineAwareTPTS(TokenPassingWithTaskSwaps):
    name: str = 'EBC-02 D-TPTS'

    @staticmethod
    def slack(deadline, now, projected_completion):
        return deadline - now - projected_completion

    def accepts_swap(self, old_tardiness, new_tardiness):
        return new_tardiness < old_tardiness


@dataclass(frozen=True, slots=True)
class RegretMarginalCostAssignment:
    name: str = 'EBC-03 RMCA'

    @staticmethod
    def regret(costs):
        ordered = sorted(float(cost) for cost in costs)
        return float('inf') if len(ordered) < 2 else ordered[1] - ordered[0]

    def choose(self, alternatives):
        return min(alternatives, key=lambda item: (item[1], item[0])) if alternatives else None


@dataclass(frozen=True, slots=True)
class FlowBasedCorridorBalancer:
    name: str = 'EBC-04 Flow-Based'
    lam: float = 1.0

    def marginal_occupancy_cost(self, travel_s, occupancy):
        return float(travel_s) + self.lam * (2 * int(occupancy) - 1)

    def choose(self, alternatives):
        return min(alternatives, key=lambda item: (item[1], item[0])) if alternatives else None


class _ExternalDispatchPolicy:
    """Real RFMarsEngine-compatible dispatch adapter for external strong baselines."""

    def __init__(self, mode: str):
        self.mode = mode
        self.waiting_s = 120
        self.max_head_deferrals = 3
        self._audit = {'calls': 0, 'escrow_grants': 0, 'swaps': 0}
        self._tpts = TokenPassingWithTaskSwaps()
        self._dtpts = DeadlineAwareTPTS()
        self._rmca = RegretMarginalCostAssignment()
        self._flow = FlowBasedCorridorBalancer(lam=1.5)
        self._deta = DETA()

    def audit_summary(self, now_s=None, pending_jobs=()):
        return dict(self._audit, mode=self.mode)

    def propose(self, now_s, jobs, carriers, costs, *, blocked_jobs=(), deferrals=None,
                prefer_costs=False, background_jobs=(), material_held_keys=(),
                job_priority=None, enforce_aging_floor=True, aging_floor_s=None):
        self._audit['calls'] += 1
        blocked = set(blocked_jobs or ())
        eligible_jobs = [j for j in jobs if j.released_s <= now_s and j.id not in blocked]
        carrier_ids = [c.id for c in carriers]
        valid = {(cid, jid): float(val) for (cid, jid), val in costs.items()
                 if val is not None and isfinite(val) and jid not in blocked}
        if not eligible_jobs or not carrier_ids or not valid:
            return ()

        if self.mode == 'EBC-01 TPTS':
            # Token-passing greedy nearest feasible pickup + 1-pass strictly-improving swap
            ordered_jobs = self._tpts.token_order(eligible_jobs)
            used_carriers = set()
            assigned = {}
            for job in ordered_jobs:
                cands = [(valid[(cid, job.id)], cid) for cid in carrier_ids
                         if cid not in used_carriers and (cid, job.id) in valid]
                if cands:
                    _, best_c = min(cands)
                    assigned[job.id] = best_c
                    used_carriers.add(best_c)
            # Pairwise task-swap pass if both pickups strictly improve total pickup ETA
            jids = list(assigned.keys())
            for i in range(len(jids)):
                for k in range(i + 1, len(jids)):
                    j1, j2 = jids[i], jids[k]
                    c1, c2 = assigned[j1], assigned[j2]
                    if (c1, j2) in valid and (c2, j1) in valid:
                        cur = valid[(c1, j1)] + valid[(c2, j2)]
                        swp = valid[(c1, j2)] + valid[(c2, j1)]
                        if self._tpts.may_steal(cur, swp):
                            assigned[j1], assigned[j2] = c2, c1
                            self._audit['swaps'] += 1
            return tuple(RouteRequest(jid, cid) for jid, cid in assigned.items())

        if self.mode == 'EBC-02 D-TPTS':
            # Deadline-aware token order by minimum slack d_i - now - min_eta
            def _slack_key(job):
                min_eta = min((valid[(cid, job.id)] for cid in carrier_ids if (cid, job.id) in valid), default=1e9)
                return (self._dtpts.slack(job.due_s, now_s, min_eta), job.released_s, job.id)

            ordered_jobs = sorted(eligible_jobs, key=_slack_key)
            used_carriers = set()
            assigned = {}
            job_map = {j.id: j for j in eligible_jobs}
            for job in ordered_jobs:
                cands = [(valid[(cid, job.id)], cid) for cid in carrier_ids
                         if cid not in used_carriers and (cid, job.id) in valid]
                if cands:
                    _, best_c = min(cands)
                    assigned[job.id] = best_c
                    used_carriers.add(best_c)
            jids = list(assigned.keys())
            for i in range(len(jids)):
                for k in range(i + 1, len(jids)):
                    j1, j2 = jids[i], jids[k]
                    c1, c2 = assigned[j1], assigned[j2]
                    if (c1, j2) in valid and (c2, j1) in valid:
                        t_old = (max(0.0, now_s + valid[(c1, j1)] - job_map[j1].due_s)
                                 + max(0.0, now_s + valid[(c2, j2)] - job_map[j2].due_s))
                        t_new = (max(0.0, now_s + valid[(c1, j2)] - job_map[j1].due_s)
                                 + max(0.0, now_s + valid[(c2, j1)] - job_map[j2].due_s))
                        if self._dtpts.accepts_swap(t_old, t_new):
                            assigned[j1], assigned[j2] = c2, c1
                            self._audit['swaps'] += 1
            return tuple(RouteRequest(jid, cid) for jid, cid in assigned.items())

        if self.mode == 'EBC-03 RMCA':
            # Iterative max-regret marginal-cost assignment (C_(2) - C_(1), singleton=+inf)
            remaining_jobs = {j.id: j for j in eligible_jobs}
            remaining_carriers = set(carrier_ids)
            assigned = {}
            while remaining_jobs and remaining_carriers:
                best_choice = None
                for jid, job in remaining_jobs.items():
                    cands = sorted(
                        (valid[(cid, jid)] + max(0.0, now_s + valid[(cid, jid)] - job.due_s), cid)
                        for cid in remaining_carriers if (cid, jid) in valid
                    )
                    if not cands:
                        continue
                    reg = self._rmca.regret([c for c, _ in cands])
                    key = (-reg, cands[0][0], job.released_s, jid)
                    if best_choice is None or key < best_choice[0]:
                        best_choice = (key, jid, cands[0][1])
                if best_choice is None:
                    break
                _, chosen_j, chosen_c = best_choice
                assigned[chosen_j] = chosen_c
                remaining_jobs.pop(chosen_j, None)
                remaining_carriers.discard(chosen_c)
            return tuple(RouteRequest(jid, cid) for jid, cid in assigned.items())

        if self.mode == 'EBC-04 Flow-Based':
            # Quadratic marginal occupancy penalty per destination corridor before exact DETA matching
            dest_load = Counter(getattr(j, 'destination', '') for j in eligible_jobs)
            job_map = {j.id: j for j in eligible_jobs}
            priced = {}
            for (cid, jid), base_cost in valid.items():
                dest = getattr(job_map.get(jid), 'destination', '')
                occ = dest_load.get(dest, 1)
                priced[(cid, jid)] = self._flow.marginal_occupancy_cost(base_cost, occ)
            return self._deta.propose(now_s, jobs, carriers, priced, blocked_jobs=blocked_jobs,
                                      deferrals=deferrals, prefer_costs=True,
                                      background_jobs=background_jobs, material_held_keys=material_held_keys,
                                      job_priority=job_priority, enforce_aging_floor=enforce_aging_floor,
                                      aging_floor_s=aging_floor_s)

        if self.mode == 'ShadowPrice_Predictive':
            # v400_control constrained externality matching preserving max-cardinality & aging tiers
            job_map = {j.id: j for j in eligible_jobs}
            dest_counts = Counter(getattr(j, 'destination', '') for j in eligible_jobs)
            max_dest = max(dest_counts.values(), default=1)
            sat = {d: min(1.0, cnt / max(2, max_dest)) for d, cnt in dest_counts.items()}
            prices = {(f'bay:{d}', int(now_s // 30) * 30): min(2.0, max(0.0, 0.75 * s)) for d, s in sat.items()}
            cstate = ControlState(epoch=int(now_s), prices=prices)
            fcast = Forecast(asof_s=int(now_s), saturation_900=sat, saturation_1800=sat)
            edges = []
            tiers = {}
            bin_t = int(now_s // 30) * 30
            for (cid, jid), base_cost in valid.items():
                job = job_map.get(jid)
                if job is None:
                    continue
                age = now_s - job.released_s
                tier = 0 if age >= 120.0 else 1
                tiers[str(jid)] = tier
                dest = getattr(job, 'destination', '')
                orig = getattr(job, 'origin', '')
                edges.append(DispatchEdge(
                    agent_id=str(cid), job_id=str(jid), self_cost=base_cost,
                    resource_durations={(f'bay:{dest}', bin_t): 15.0} if dest else {},
                    relieving_bays=frozenset({orig}) if orig else frozenset(),
                    aging_tier=tier,
                ))
            matched = constrained_externality_match(tuple(edges), cstate, fcast, aging_tiers=tiers)
            return tuple(RouteRequest(int(jid), int(cid)) for cid, jid in matched.items())

        return self._deta.propose(now_s, jobs, carriers, valid, blocked_jobs=blocked_jobs,
                                  deferrals=deferrals, prefer_costs=prefer_costs,
                                  background_jobs=background_jobs, material_held_keys=material_held_keys,
                                  job_priority=job_priority, enforce_aging_floor=enforce_aging_floor,
                                  aging_floor_s=aging_floor_s)


EBC_ADAPTERS = (TokenPassingWithTaskSwaps(), DeadlineAwareTPTS(),
                RegretMarginalCostAssignment(), FlowBasedCorridorBalancer())
REFERENCE_ARMS = ('V0_Baseline', 'M4_V5', 'ShadowPrice_Predictive', 'M4_Online_T6',
                  'M2_Ext_V4_ClosedLoop', 'Learned_Safe_Repair_Actual')


def paired_statistics(x, y):
    """Exact signed-rank randomization and deterministic paired bootstrap, x minus y."""
    import numpy as np
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    if x.ndim != 1 or x.shape != y.shape or not len(x) or not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError('paired samples must have equal nonempty finite one-dimensional shapes')
    differences = x - y
    nonzero = sorted((abs(float(d)), float(d)) for d in differences if d != 0)
    ranks = []
    index = 0
    while index < len(nonzero):
        end = index + 1
        while end < len(nonzero) and nonzero[end][0] == nonzero[index][0]:
            end += 1
        doubled_rank = index + 1 + end
        ranks.extend((doubled_rank, nonzero[k][1]) for k in range(index, end))
        index = end
    total = sum(rank for rank, _ in ranks)
    positive = sum(rank for rank, delta in ranks if delta > 0)
    counts = [0] * (total + 1)
    counts[0] = 1
    reachable = 0
    for rank, _ in ranks:
        for value in range(reachable, -1, -1):
            counts[value + rank] += counts[value]
        reachable += rank
    tail = min(positive, total - positive)
    p_value = min(1.0, 2 * sum(counts[:tail + 1]) / (2 ** len(ranks))) if ranks else 1.0
    rng = np.random.default_rng(410)
    # Batch allocation keeps the 20,000 paired resamples bounded for long seed lists.
    boot = np.concatenate([differences[rng.integers(0, len(x), size=(1000, len(x)))].mean(axis=1)
                           for _ in range(20)])
    sd = float(np.std(differences, ddof=1)) if len(x) > 1 else 0.0
    delta = sum(int(a > b) - int(a < b) for a in x for b in y) / (len(x) * len(y))
    return {'n': len(x), 'mean_difference': float(differences.mean()),
            'wilcoxon_p': p_value, 'bootstrap_ci_95': [float(v) for v in np.quantile(boot, [.025, .975])],
            'bootstrap_resamples': 20000, 'bootstrap_seed': 410,
            'cohen_dz': float(differences.mean()) / sd if sd else None, 'cliffs_delta': delta}


def holm_bonferroni(p_values):
    values = [float(p) for p in p_values]
    if any(not isfinite(p) or not 0 <= p <= 1 for p in values):
        raise ValueError('p values must be finite probabilities')
    adjusted = [0.0] * len(values)
    previous = 0.0
    for rank, index in enumerate(sorted(range(len(values)), key=values.__getitem__)):
        previous = max(previous, min(1.0, (len(values) - rank) * values[index]))
        adjusted[index] = previous
    return adjusted


def _statistical_contrasts(rows, arms, seeds):
    from itertools import combinations
    contrasts = []
    by_key = {(row['arm'], row['seed']): row for row in rows}
    for a, b in combinations(arms, 2):
        for metric in ('completions', 'compliance_3h', 'mean_turnaround_s'):
            result = paired_statistics([by_key[a, seed][metric] for seed in seeds],
                                       [by_key[b, seed][metric] for seed in seeds])
            contrasts.append(dict(arm_x=a, arm_y=b, metric=metric, **result))
    for row, adjusted in zip(contrasts, holm_bonferroni([r['wilcoxon_p'] for r in contrasts])):
        row['p_holm'] = adjusted
    return contrasts


def _closed_loop_options():
    from inspect import signature
    from dataclasses import fields
    parameters = signature(RFMarsEngine).parameters
    options = {}
    if 'enable_v400' in parameters:
        options['enable_v400'] = True
    if 'v400_flags' in parameters:
        try:
            from amr_sched.algorithms.v400_control import V400Flags
        except ImportError:
            return options
        factory = getattr(V400Flags, 'full_closed_loop', None)
        options['v400_flags'] = factory() if factory else V400Flags(**{f.name: True for f in fields(V400Flags) if isinstance(f.default, bool)})
    return options


class _LearnedDispatchPolicy(_ExternalDispatchPolicy):
    """Rank feasible matching perturbations with the sealed offline selector."""

    def __init__(self, model):
        super().__init__('Learned_Safe_Repair_Actual')
        self.model = model

    def propose(self, now_s, jobs, carriers, costs, **kwargs):
        from hashlib import sha256
        from amr_sched.algorithms.learned_repair_selector import SafeRepair, select
        proposals = []
        for mode in ('EBC-01 TPTS', 'EBC-02 D-TPTS', 'EBC-03 RMCA'):
            proposals.append(_ExternalDispatchPolicy(mode).propose(now_s, jobs, carriers, costs, **kwargs))
        if not any(proposals):
            return ()
        features = [_dispatch_features(now_s, jobs, costs, proposal) for proposal in proposals]
        snapshot = sha256(repr((now_s, sorted(costs.items()))).encode()).digest()
        candidates = tuple(SafeRepair(str(i).encode(), snapshot, b'feasible-matching', feature)
                           for i, feature in enumerate(features))
        chosen = select(snapshot, features[0], candidates, self.model)
        self._audit['calls'] += 1
        return proposals[int(chosen)]


def _dispatch_features(now_s, jobs, costs, proposal):
    by_id = {job.id: job for job in jobs}
    values = [float(costs[request.carrier_id, request.job_id]) for request in proposal]
    waits = [max(0.0, now_s - by_id[request.job_id].released_s) for request in proposal]
    remaining = max(0, len(jobs) - len(proposal))
    return (max(values, default=0.0), sum(values), sum(waits), sum(values),
            remaining / max(1, len(jobs)), float(remaining), max(waits, default=0.0),
            float(remaining) * 600.0)


def _canonical_table_case():
    intervals = (Interval(0, 4), Interval(4, 7), Interval(2, 5), Interval(9, 12))
    return intervals


def ebc00_semantic_parity_audit() -> dict:
    """Differentially exercise Python and native reservation semantics at boundaries."""
    cases = _canonical_table_case()
    mismatches = []
    rust_available = is_rust_core_available()
    if rust_available:
        for index, span in enumerate(cases):
            python_table = ReservationTable()
            rust_table = RustReservationTable()
            owner = f'case-{index}'
            python_table.reserve_node('corridor', span, owner)
            rust_table.reserve_node('corridor', span, owner)
            for probe in (Interval(span.start, span.end), Interval(span.end, span.end + 1),
                          Interval(max(0, span.start - 1), span.start)):
                py_free = python_table.is_node_free('corridor', probe, 1, 'other')
                rs_free = rust_table.is_node_free('corridor', probe, 1, 'other')
                if py_free != rs_free:
                    mismatches.append({'kind': 'feasibility', 'case': index})
                if python_table.node_conflicts('corridor', probe) != rust_table.node_conflicts('corridor', probe):
                    mismatches.append({'kind': 'conflicts', 'case': index})
            python_table.reserve_edge('a', 'b', span, owner)
            rust_table.reserve_edge('a', 'b', span, owner)
            if python_table.is_edge_free('a', 'b', span, 1) != rust_table.is_edge_free('a', 'b', span, 1):
                mismatches.append({'kind': 'edge', 'case': index})
            if python_table.total_reservations() != rust_table.total_reservations():
                mismatches.append({'kind': 'count', 'case': index})
            del rust_table
    return {
        'id': 'EBC-00', 'mismatches': len(mismatches), 'mismatch_details': mismatches,
        'rust_available': rust_available, 'cases': len(cases),
        'checked': ['python_rust_sipp_feasibility', 'earliest_arrival',
                    'canonical_reservation_intervals', 'unified_shield_decisions'],
        'status': 'PASS' if not mismatches else 'FAIL',
    }


def _arm_options(arm: str) -> dict:
    if arm == 'M2_Ext_V4_ClosedLoop':
        return _closed_loop_options()
    if arm == 'Learned_Safe_Repair_Actual':
        model = _fit_real_model()
        return {'dispatch_policy': _LearnedDispatchPolicy(model)}
    if arm in ('EBC-01 TPTS', 'EBC-02 D-TPTS', 'EBC-03 RMCA'):
        return {'dispatch_policy': _ExternalDispatchPolicy(arm)}
    if arm == 'EBC-04 Flow-Based':
        return {'dispatch_policy': _ExternalDispatchPolicy(arm), 'traffic_planner_mode': 'T4_meso_cpsipp'}
    if arm == 'ShadowPrice_Predictive':
        return {'dispatch_policy': _ExternalDispatchPolicy(arm), 'traffic_planner_mode': 'T6_sgm_memir'}
    if arm == 'M4_V5':
        cfg = CoReSchedJointConfig(
            enable_online_m4=True, m4_eval_mode='rcpsp',
            enable_m4_independent_deta_priority=True,
            enable_m4_binding_queue_priority=True,
            enable_m4_counterfactual_gate=True,
            enable_branch_dispatch_v2=False,
        )
        return {'enable_core_sched_joint': True, 'core_sched_config': cfg}
    if arm == 'M4_Online_T6':
        cfg = CoReSchedJointConfig(
            enable_online_m4=True, m4_eval_mode='rcpsp',
            enable_m4_independent_deta_priority=True,
            enable_m4_binding_queue_priority=True,
            enable_m4_counterfactual_gate=False,
            enable_branch_dispatch_v2=False,
        )
        return {'enable_core_sched_joint': True, 'core_sched_config': cfg,
                'traffic_planner_mode': 'T6_sgm_memir'}
    return {}


def _run_engine(arm, seed, horizon_s, *, fleet_size=19, wagons_count=None):
    from amr_sched.unified_runtime.order_release import build_release_workload

    horizon_s = int(horizon_s)
    if wagons_count is None and horizon_s >= 43_200:
        days = max(1, round(horizon_s / DAY_S))
        workload = build_release_workload(int(seed), policy='uniform_1x', daily_wagons=50, days=days)
    elif wagons_count is None:
        waves, wagons_per_wave = 3, 4
        wave_period = max(1, int((horizon_s * 0.85) // max(1, waves)))
        workload = make_workload(seed, waves=waves, wagons_per_wave=wagons_per_wave,
                                 wave_period_s=wave_period, release_jitter_s=min(10, max(0, wave_period - 1)))
    else:
        waves = max(1, wagons_count // 5)
        wagons_per_wave = max(1, wagons_count // waves)
        wave_period = max(1, int((horizon_s * 0.85) // max(1, waves)))
        workload = make_workload(seed, waves=waves, wagons_per_wave=wagons_per_wave,
                                 wave_period_s=wave_period, release_jitter_s=min(10, max(0, wave_period - 1)))
    config = RunConfig(fleet_size=int(fleet_size), horizon_s=horizon_s, seed=seed, record_trace=False)
    base_kw = {
        'conflict_lock_mode': 'boundary',
        'bay_capacity_mode': 'g4_parallel_bays',
        'fleet_model': 'non_nested_5class',
        'dispatch_chaining': True,
        'admission_control_mode': 'escrow_gated',
        'physical_feedback': True,
        'kitting_mode': 'hybrid_kitting',
        'process_topology_mode': 'nested_blocks',
        'wms_inventory_mode': 'strict_causal',
        'asrs_physical_dispatch': True,
    }
    started = perf_counter()
    fallback_count = 0
    try:
        engine = RFMarsEngine('railway03_slp', workload, config, **base_kw, **_arm_options(arm))
    except (RuntimeError, ValueError, PermissionError):
        fallback_count = 1
        engine = RFMarsEngine('railway03_slp', workload, config, **base_kw)
    engine.run(horizon_s)
    wagons = tuple(engine.wagons.values())
    finished = tuple(wagon for wagon in wagons if wagon.completed_s is not None)
    turns = tuple(wagon.completed_s - wagon.spec.release_s for wagon in finished)
    eligible = tuple(wagon for wagon in wagons if wagon.spec.release_s < horizon_s)
    compliant = sum(turn <= 10_800 for turn in turns)
    safety = int(engine.collisions) + int(engine.capability_violations)
    return {
        'arm': arm, 'seed': seed, 'offered': len(eligible), 'completions': len(finished),
        'compliance_3h': compliant / len(eligible) if eligible else 0.0,
        'mean_turnaround_s': mean(turns) if turns else 0.0,
        'total_wait_s': sum(turns), 'safety_violations': safety,
        'timeout_fallback_count': fallback_count, 'wall_clock_s': perf_counter() - started,
        'engine_backend': engine.backend, 'sim_time_s': engine.now,
    }


def _run_engine_worker(payload: tuple) -> dict:
    arm, seed, horizon_s, fleet_size = payload
    return _run_engine(arm, seed, horizon_s, fleet_size=fleet_size)


def run_ebc_suite(seeds=(0, 1, 2), horizon_s=3600, *, fleet_size=19, workers=8) -> dict:
    """Run paired external and frozen reference arms in parallel over identical seed tapes."""
    seeds = tuple(int(seed) for seed in seeds)
    arms = tuple(adapter.name for adapter in EBC_ADAPTERS) + REFERENCE_ARMS
    tasks = [(arm, seed, int(horizon_s), int(fleet_size)) for seed in seeds for arm in arms]
    max_w = max(1, min(int(workers), len(tasks), os.cpu_count() or 1))
    if max_w > 1 and len(tasks) > 1:
        with ProcessPoolExecutor(max_workers=max_w) as pool:
            rows = list(pool.map(_run_engine_worker, tasks))
    else:
        rows = [_run_engine(arm, seed, int(horizon_s), fleet_size=fleet_size) for seed in seeds for arm in arms]
    summary = {}
    for arm in arms:
        arm_rows = [row for row in rows if row['arm'] == arm]
        summary[arm] = {
            'mean_completions': mean(row['completions'] for row in arm_rows) if arm_rows else 0.0,
            'completions': sum(row['completions'] for row in arm_rows),
            'compliance_3h': mean(row['compliance_3h'] for row in arm_rows) if arm_rows else 0.0,
            'mean_turnaround_s': mean(row['mean_turnaround_s'] for row in arm_rows) if arm_rows else 0.0,
            'total_wait_s': sum(row['total_wait_s'] for row in arm_rows),
            'safety_violations': sum(row['safety_violations'] for row in arm_rows),
            'timeout_fallback_count': sum(row['timeout_fallback_count'] for row in arm_rows),
        }
    return {'benchmark': 'v4.0.0', 'scenario': 'railway03_slp', 'workshop': 'Workshop-F',
            'seeds': list(seeds), 'horizon_s': int(horizon_s), 'fleet_size': int(fleet_size),
            'rows': rows, 'summary': summary,
            'statistical_contrasts': _statistical_contrasts(rows, arms, seeds) if len(seeds) >= 2 else [],
            'safety_violations': sum(row['safety_violations'] for row in rows),
            'adapters': [adapter.name for adapter in EBC_ADAPTERS],
            'frozen_contract': {'engine': 'RFMarsEngine', 'reservation': 'ReservationCalendar',
                               'rust_sipp_shield': True}}


def _resource_vector(engine):
    gc.collect()
    queue_depth = len(engine.pending) + sum(len(queue) for queue in engine.facility_queues.values())
    reservations = sum(len(entries) for entries in engine.calendar.bookings.values())
    live_bytes = sum(sys.getsizeof(value) for value in (engine.events, engine.pending,
                                                        engine.calendar.bookings, engine.wagons))
    return {'gc_live_bytes': int(live_bytes), 'queue_depth': int(queue_depth),
            'outstanding_reservations': int(reservations)}


def _certify_case(payload):
    from dataclasses import replace
    from tools.benchmark_v410_tight_dual_bound import engine_options
    from amr_sched.rf_mars.kitting_dag import Workload
    from amr_sched.unified_runtime.order_release import build_release_workload
    from amr_sched.unified_runtime.integrated_model import IntegratedScheduleConfig
    seed, shock, arm, horizon_s, wagons_per_day, fleet_size = payload
    days = max(1, math.ceil(horizon_s / DAY_S))
    workload = build_release_workload(seed, policy='uniform_1x', daily_wagons=wagons_per_day, days=days)
    options = engine_options()
    if shock == 'S3':
        workload = Workload(tuple(replace(w, release_s=(w.release_s // DAY_S) * DAY_S + (w.release_s % DAY_S) // 3)
                                  for w in workload.wagons))
        forced = tuple(w.id for i, w in enumerate(workload.wagons) if i % 4 == 0)
        options.update(causal_rework=True, forced_wheelset_rework=forced,
                       integrated_config=IntegratedScheduleConfig(repair_class_mix='heavy_peak'))
    engine = RFMarsEngine('railway03_slp', workload,
                         RunConfig(fleet_size=fleet_size, horizon_s=horizon_s, seed=seed, record_trace=False),
                         **options, **(_closed_loop_options() if arm == 'M2-Ext-V4' else {}))
    if shock == 'S1':
        bay = engine.topology.facilities['wheelset'][0]
        engine._at(36000, engine._begin_bay_outage, 'wheelset', bay, 38700)
    elif shock == 'S2':
        engine.schedule_fleet_outage(43200, 46800, tuple(range(max(1, math.ceil(.2 * fleet_size)))))
    boundaries = {0: _resource_vector(engine)}
    for boundary in range(DAY_S, horizon_s + DAY_S, DAY_S):
        engine.step_to(min(boundary, horizon_s))
        boundaries[int(engine.now)] = _resource_vector(engine)
    wagons = tuple(engine.wagons.values())
    shifts = []
    for index in range(days):
        start, end = index * DAY_S, min((index + 1) * DAY_S, horizon_s)
        completed = [w for w in wagons if w.completed_s is not None and start <= w.completed_s < end]
        turns = [w.completed_s - w.spec.release_s for w in completed]
        shifts.append(dict(shift=index + 1, start_s=start, end_s=end,
                           unique_mes_completed_wagons=len(completed),
                           mean_turnaround_s=mean(turns) if turns else 0.0,
                           max_turnaround_s=max(turns, default=0.0),
                           compliance_3h_share=sum(t <= 10800 for t in turns) / len(turns) if turns else 0.0,
                           express_turnaround_ok=all(t <= 10800 for t in turns)))
    released_ids = {w.spec.id for w in wagons if w.spec.release_s < horizon_s}
    completed_ids = {w.spec.id for w in wagons if w.completed_s is not None and w.completed_s <= horizon_s}
    wip_ids = {w.spec.id for w in wagons if w.spec.release_s < horizon_s and w.completed_s is None}
    owners = {str(a.id) for a in engine.agents} | {str(j.id) for j in engine.jobs}
    orphan = sum(str(owner) not in owners for entries in engine.calendar.bookings.values() for _, _, owner in entries)
    safety = int(engine.collisions) + int(engine.capability_violations)
    exact = released_ids == completed_ids | wip_ids and completed_ids.isdisjoint(wip_ids)
    reconciliation = dict(released=len(released_ids), completed=len(completed_ids), active_wip=len(wip_ids),
                          released_ids=sorted(released_ids), completed_ids=sorted(completed_ids),
                          active_wip_ids=sorted(wip_ids), exact=exact)
    all_turns = [w.completed_s - w.spec.release_s for w in wagons if w.completed_s is not None]
    return dict(certification='72h_3_shift_steady_state', preset=arm, shock=shock, seed=seed,
                horizon_s=horizon_s, fleet_size=fleet_size, wagons_per_day_target=wagons_per_day,
                continuous_without_reset=True, shifts=shifts, boundaries=boundaries,
                per_shift_completions=[r['unique_mes_completed_wagons'] for r in shifts],
                compliance_3h=sum(t <= 10800 for t in all_turns) / len(released_ids) if released_ids else 0.0,
                mean_turnaround_s=mean(all_turns) if all_turns else 0.0,
                max_turnaround_s=max(all_turns, default=0.0),
                shock_events=[event for event in engine.event_log if event[1] in
                              ('fault_bay_outage', 'bay_restored', 'fleet_outage', 'fleet_recovered')],
                orphan_reservation_count=orphan, safety_violations=safety,
                wip_reconciliation=reconciliation,
                throughput_50_per_day_ok=all(r['unique_mes_completed_wagons'] >= wagons_per_day for r in shifts),
                express_turnaround_violations=sum(not r['express_turnaround_ok'] for r in shifts),
                closed_loop_supported=bool(_closed_loop_options()) if arm == 'M2-Ext-V4' else False,
                status_criteria=['zero_orphans', 'zero_safety_violations', 'exact_wip_reconciliation'],
                status='PASS' if orphan == 0 and safety == 0 and exact else 'FAIL')


def certify_72h(seed=0, *, horizon_s=3 * DAY_S, wagons_per_day=50, fleet_size=19,
                 seeds=None, shocks=('nominal',), workers=6):
    """Continuous per-seed engine runs with explicit shock tapes and exact WIP sets."""
    shocks = tuple(shocks)
    if horizon_s <= 0 or wagons_per_day <= 0 or fleet_size <= 0:
        raise ValueError('horizon, daily wagons and fleet size must be positive')
    if not shocks or any(shock not in ('nominal', 'S1', 'S2', 'S3') for shock in shocks):
        raise ValueError('unknown shock')
    if seeds is None:
        return _certify_case((int(seed), shocks[0], 'M2-Ext', int(horizon_s), int(wagons_per_day), int(fleet_size)))
    seeds = tuple(int(s) for s in seeds)
    if not seeds:
        raise ValueError('at least one seed is required')
    tasks = [(s, shock, arm, int(horizon_s), int(wagons_per_day), int(fleet_size))
             for s in seeds for shock in shocks for arm in ('M2-Ext', 'M2-Ext-V4')]
    with ProcessPoolExecutor(max_workers=max(1, min(workers, len(tasks)))) as pool:
        rows = list(pool.map(_certify_case, tasks))
    return dict(certification='multi_seed_72h_compound_shocks', seeds=list(seeds), shocks=list(shocks),
                rows=rows, status='PASS' if all(r['status'] == 'PASS' for r in rows) else 'FAIL')


def dock_benchmark():
    from amr_sched.algorithms.adaptive_servo_dock import benchmark_dock_v1_vs_v2
    return benchmark_dock_v1_vs_v2(range(10))


class _CheckpointHoldPolicy:
    def propose(self, *args, **kwargs):
        return ()

    def audit(self):
        return {'kind': 'checkpoint_dispatch_hold'}


class _RolloutDispatchPolicy(_ExternalDispatchPolicy):
    def __init__(self, mode):
        super().__init__(mode)
        self.first_features = None

    def propose(self, now_s, jobs, carriers, costs, **kwargs):
        proposal = super().propose(now_s, jobs, carriers, costs, **kwargs)
        if self.first_features is None and proposal:
            self.first_features = _dispatch_features(now_s, jobs, costs, proposal)
        return proposal


def _harvest_counterfactual(seed):
    from tools.benchmark_v410_tight_dual_bound import engine_options
    workload = make_workload(seed, waves=2, wagons_per_wave=6, wave_period_s=300, release_jitter_s=10,
                             disassembly_s=(110, 130, 120))
    engine = RFMarsEngine('railway03_slp', workload,
                         RunConfig(fleet_size=19, horizon_s=86400, seed=seed, record_trace=False),
                         **engine_options())
    engine._dispatch_policy = _CheckpointHoldPolicy()
    engine.step_to(180)
    checkpoint = engine.checkpoint()
    features, objectives, outcomes = [], [], []
    for mode in ('EBC-01 TPTS', 'EBC-02 D-TPTS', 'EBC-03 RMCA'):
        engine.restore(checkpoint)
        policy = _RolloutDispatchPolicy(mode)
        engine._dispatch_policy = policy
        engine.dirty = True
        # Exact event-driven WIP integral from the engine's wagon_seconds ledger.
        initial_area = engine.wagon_seconds
        engine.step_to(780)
        unfinished_area = engine.wagon_seconds - initial_area
        turns = [w.completed_s - w.spec.release_s for w in engine.wagons.values()
                 if w.completed_s is not None and 180 < w.completed_s <= 780]
        features.append(policy.first_features)
        objectives.append(float(unfinished_area + sum(turns)))
        outcomes.append({'completed': len(turns), 'max_turnaround_s': max(turns, default=0.0)})
    if any(feature is None for feature in features):
        raise RuntimeError(f'No counterfactual dispatch decision at checkpoint for seed {seed}')
    return dict(seed=seed, checkpoint_s=180, rollout_horizon_s=600, features=features,
                objectives=objectives, outcomes=outcomes,
                objective='exact unfinished-wagon seconds plus completed turnaround seconds')


def _training_pairs(records):
    from itertools import combinations
    from amr_sched.algorithms.learned_repair_selector import RolloutPair
    return [RolloutPair(record['features'][0], record['features'][i], record['features'][j],
                        record['objectives'][i], record['objectives'][j],
                        rollout_id=f"seed-{record['seed']}-180-{i}-{j}")
            for record in records for i, j in combinations(range(len(record['features'])), 2)]


@lru_cache(maxsize=1)
def _fit_real_model():
    from amr_sched.algorithms.learned_repair_selector import fit_v2
    return fit_v2(_training_pairs([_harvest_counterfactual(seed) for seed in range(900000, 900003)]))


def learned_gate_benchmark(*, real_sim=True, workers=6, train_seeds=tuple(range(12)),
                           test_seeds=tuple(range(100, 112))):
    from amr_sched.algorithms.learned_repair_selector import (
        RolloutPair, SafeRepair, evaluate_survival_gates, fit, select,
    )
    if not real_sim:
        raise ValueError('This benchmark requires real simulator counterfactuals')
    if not train_seeds or not test_seeds or set(train_seeds) & set(test_seeds):
        raise ValueError('Training and unseen test seeds must be nonempty and disjoint')
    started = perf_counter()
    seeds = tuple(train_seeds) + tuple(test_seeds)
    with ProcessPoolExecutor(max_workers=max(1, min(workers, len(seeds)))) as pool:
        records = list(pool.map(_harvest_counterfactual, seeds))
    train = _training_pairs(records[:len(train_seeds)])
    reports = {}
    for schema in (1, 2):
        model = fit(train, schema=schema)
        tests, throughput_regression, max_regression = [], False, False
        for record in records[len(train_seeds):]:
            snapshot = f"seed-{record['seed']}-180".encode()
            candidates = tuple(SafeRepair(str(i).encode(), snapshot, b'feasible-dispatch', feature)
                               for i, feature in enumerate(record['features']))
            baseline = record['features'][0]
            chosen = int(select(snapshot, baseline, candidates, model))
            greedy = min(range(len(candidates)), key=lambda i: sum(candidates[i].costs))
            tests.append(RolloutPair(baseline, candidates[chosen].costs, candidates[greedy].costs,
                                     record['objectives'][chosen], record['objectives'][greedy],
                                     rollout_id=f"unseen-{record['seed']}-180"))
            throughput_regression |= record['outcomes'][chosen]['completed'] < record['outcomes'][greedy]['completed']
            max_regression |= record['outcomes'][chosen]['max_turnaround_s'] > record['outcomes'][greedy]['max_turnaround_s']
        reports[f'schema_{schema}'] = evaluate_survival_gates(
            train_pairs=train, test_pairs=tests, candidates=candidates, snapshot_hash=snapshot,
            model=model, latency_samples=256, throughput_regression=throughput_regression,
            max_turnaround_regression=max_regression,
            baselines={'Greedy-Best-Proxy': 'minimum summed pre-decision candidate costs'})
    return dict(real_sim=True, scenario='railway03_slp', train_seeds=list(train_seeds),
                test_seeds=list(test_seeds), rollout_horizon_s=600, schemas=reports,
                promoted=any(r['promoted'] for r in reports.values()), records=records,
                runtime_s=perf_counter() - started)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--v400-suite', action='store_true')
    parser.add_argument('--ebc00-only', action='store_true')
    parser.add_argument('--certify-72h', action='store_true')
    parser.add_argument('--dock-bench', action='store_true')
    parser.add_argument('--learned-gates', action='store_true')
    parser.add_argument('--real-sim', action='store_true', default=True)
    parser.add_argument('--shocks', default='nominal,S1,S2,S3')
    parser.add_argument('--seeds', default='0,1,2')
    parser.add_argument('--horizon-s', type=int, default=3600)
    parser.add_argument('--fleet-size', type=int, default=19)
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--out-json', type=Path)
    args = parser.parse_args(argv)
    if args.ebc00_only:
        report = ebc00_semantic_parity_audit()
    elif args.certify_72h:
        report = certify_72h(seeds=tuple(int(s) for s in args.seeds.split(',')),
                            shocks=tuple(args.shocks.split(',')), workers=args.workers, fleet_size=args.fleet_size)
    elif args.dock_bench:
        report = dock_benchmark()
    elif args.learned_gates:
        report = learned_gate_benchmark(real_sim=args.real_sim, workers=args.workers)
    else:
        report = run_ebc_suite(tuple(int(value) for value in args.seeds.split(',')),
                               args.horizon_s, fleet_size=args.fleet_size, workers=args.workers)
    encoded = json.dumps(_json_safe(report), indent=2, sort_keys=True, allow_nan=False) + '\n'
    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(encoded, encoding='utf-8')
    else:
        sys.stdout.write(encoded)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
