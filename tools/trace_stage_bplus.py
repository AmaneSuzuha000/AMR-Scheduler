"""General causal event-trace and single-factor mechanism ablation tool.

Unlike single-seed ad-hoc scripts, this utility accepts any recipe, seed,
window, and arm list, captures the first meaningful dispatch divergence across
arms, extracts per-wagon process timelines, and records full compute-budget
telemetry (wall time, M4/LNS2/WinkTPG/externality latencies, useful-replan
ratio, and hard-constraint evidence).
"""
from __future__ import annotations

import argparse
import ctypes
import json
import math
import platform
import sys
from hashlib import sha256
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
TOOLS = Path(__file__).resolve().parent
for path in (str(ROOT), str(TOOLS)):
    if path not in sys.path:
        sys.path.insert(0, path)

import benchmark_r2_m4_paired as paired  # noqa: E402

from amr_sched.algorithms.v400_control import V400Flags  # noqa: E402
from amr_sched.rf_mars.simulator import RunConfig  # noqa: E402
from amr_sched.unified_runtime.objective_contract import GlobalObjectiveEvaluator  # noqa: E402
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine  # noqa: E402
from amr_sched.unified_runtime.session import UnifiedSession  # noqa: E402
from amr_sched.unified_runtime.shift_takt import ShiftCalendar  # noqa: E402

B1_FLAGS = dict(shadow_prices=True, causal_conwip=True, causal_deta=True, causal_charge_deferral=True)

ARM_SPECS = {
    'B0_legacy': dict(core='V0', flags={}, t6=False, corridor=False, r3=False),
    'B0_safety': dict(core='V0', flags={}, t6=False, corridor=False, r3=True),
    'no_deta_T6': dict(core='V0', flags={}, t6=True, corridor=True, r3=True),
    'B1_price_coupled': dict(core='V0', flags=B1_FLAGS, t6=True, corridor=True, r3=True),
    'B1_price_only': dict(core='V0', flags=dict(shadow_prices=True, causal_deta=True),
                          t6=False, corridor=False, r3=True),
    'B1_plus_LNS': dict(core='V0', flags={**B1_FLAGS, 'coop_lns2_pbs': True},
                        t6=True, corridor=True, r3=True),
    'B1_plus_Wink': dict(core='V0', flags={**B1_FLAGS, 'active_wink_tpg': True},
                         t6=True, corridor=True, r3=True),
    'B1_plus_LNS_Wink': dict(core='V0', flags={**B1_FLAGS, 'coop_lns2_pbs': True, 'active_wink_tpg': True},
                             t6=True, corridor=True, r3=True),
    'B1_plus_V5': dict(core='V5', flags=B1_FLAGS, t6=True, corridor=True, r3=True),
    'B2_full_coupled': dict(
        core='V5',
        flags={**B1_FLAGS, 'coop_lns2_pbs': True, 'active_wink_tpg': True, 'corridor_evacuation': True},
        t6=True, corridor=True, r3=True,
    ),
    'B2_no_T6': dict(
        core='V5',
        flags={**B1_FLAGS, 'coop_lns2_pbs': True, 'active_wink_tpg': True, 'corridor_evacuation': True},
        t6=False, corridor=True, r3=True,
    ),
}


def _peak_rss_mib() -> float | None:
    if sys.platform == 'win32':
        class _ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [
                ('cb', ctypes.c_ulong),
                ('PageFaultCount', ctypes.c_ulong),
                ('PeakWorkingSetSize', ctypes.c_size_t),
                ('WorkingSetSize', ctypes.c_size_t),
                ('QuotaPeakPagedPoolUsage', ctypes.c_size_t),
                ('QuotaPagedPoolUsage', ctypes.c_size_t),
                ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t),
                ('QuotaNonPagedPoolUsage', ctypes.c_size_t),
                ('PagefileUsage', ctypes.c_size_t),
                ('PeakPagefileUsage', ctypes.c_size_t),
            ]
        counters = _ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        k32 = ctypes.windll.kernel32
        fn = k32.K32GetProcessMemoryInfo
        fn.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
        fn.restype = ctypes.c_bool
        if fn(ctypes.c_void_p(-1), ctypes.byref(counters), counters.cb):
            return round(counters.PeakWorkingSetSize / (1024 * 1024), 3)
        return None
    import resource
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    divisor = (1024 * 1024) if sys.platform == 'darwin' else 1024
    return round(rss / divisor, 3)


def _latency_summary(samples_ms, *, guard_ms=8.0):
    if not samples_ms:
        return dict(count=0, total_ms=0.0, p50_ms=0.0, p95_ms=0.0, p99_ms=0.0,
                    max_ms=0.0, over_guard_count=0, guard_ms=guard_ms)
    ordered = sorted(float(x) for x in samples_ms)
    n = len(ordered)

    def pct(q):
        return ordered[min(n - 1, max(0, math.ceil(n * q) - 1))]

    return dict(
        count=n,
        total_ms=round(sum(ordered), 3),
        p50_ms=round(pct(0.50), 4),
        p95_ms=round(pct(0.95), 4),
        p99_ms=round(pct(0.99), 4),
        max_ms=round(ordered[-1], 4),
        over_guard_count=sum(1 for x in ordered if x > guard_ms),
        guard_ms=guard_ms,
    )


def _trace_arm(recipe: str, seed: int, window_s: int, followup_s: int, arm: str,
               *, deterministic_budget: bool):
    spec = paired.RECIPES[recipe]
    arm_cfg = ARM_SPECS[arm]
    workload, overrides, tape = paired.exogenous_tape(recipe, seed)

    active = {'engine': None, 'dispatches': []}
    orig_assign = RFMarsEngine._assign

    def hooked_assign(self, agent, job):
        if self is active['engine']:
            now = float(self.now)
            ok = orig_assign(self, agent, job)
            active['dispatches'].append(dict(
                t=now, agent=int(agent.id), job=int(job.id), phase=job.phase,
                wagon=None if job.wagon is None else int(job.wagon),
                component=job.component, origin=job.origin, destination=job.destination,
                ok=ok is not False,
            ))
            return ok
        return orig_assign(self, agent, job)

    RFMarsEngine._assign = hooked_assign
    started = perf_counter()
    try:
        flags = V400Flags(**arm_cfg['flags']) if arm_cfg['flags'] else None
        session = UnifiedSession.from_preset(
            f'trace-{recipe}-{seed}-{arm}', 'railway03_slp', preset='M2-Ext',
            workload=workload,
            config=RunConfig(seed=seed, fleet_size=spec['fleet'], horizon_s=followup_s),
            tick_s=window_s, frame_retention=1, shift_calendar=ShiftCalendar.preset(spec['hours']),
            repair_class_mix=spec['mix'], station_priority_mode='spt',
            bay_capacities_override=spec['bays'], due_allowance_multiplier=spec['due'],
            fleet_model='non_nested_5class', physical_feedback=True,
            reservation_backend='native', causal_rework=True, enable_dynamic_recovery=True,
            enable_pdg_liveness=True, enable_core_sched_joint=True,
            core_sched_config=paired.build_variant_config(arm_cfg['core']),
            v400_coupling='orthogonal', enable_v400=bool(flags), v400_flags=flags,
            traffic_planner_mode='T6_sgm_memir' if arm_cfg['t6'] else 'T0_contiguous',
            enable_corridor_evacuation=arm_cfg['corridor'],
            enable_r3_runtime=arm_cfg['r3'],
            deterministic_v400_budget=deterministic_budget,
            **overrides,
        )
        engine = session._engine
        active['engine'] = engine
        session.run(window_s)
        session.run(followup_s)
    finally:
        RFMarsEngine._assign = orig_assign
        wall_s = perf_counter() - started
    peak_rss_mib = _peak_rss_mib()

    snapshot = GlobalObjectiveEvaluator.capture_session(
        session, horizon_s=followup_s, offer_cutoff_s=window_s,
    )
    evaluation = GlobalObjectiveEvaluator.evaluate(
        snapshot, expected_revision=session.latest_frame.state_revision,
    )
    audit = engine._core_sched_joint.audit() if engine._core_sched_joint else {}
    m4 = audit.get('m4_telemetry', {})
    replans = int(audit.get('replans', 0))
    m4_committed = int(m4.get('candidates_committed', 0))
    lns_triggered = int(engine._v400_metrics.get('lns2_pbs_triggered', 0))
    lns_committed = int(engine._v400_metrics.get('lns2_pbs_committed', 0))
    offered_wagons = {}
    for wid, wagon in sorted(engine.wagons.items()):
        arrival = float(engine._exogenous_arrivals[wid])
        if arrival < window_s:
            offered_wagons[str(wid)] = dict(
                release_s=arrival,
                due_s=float(engine._wagon_due(wagon)),
                admitted_s=engine._wagon_admitted_s.get(wid),
                disassembly_start_s=wagon.disassembly_start_s,
                disassembly_end_s=wagon.disassembly_end_s,
                assembly_start_s=wagon.assembly_start_s,
                completed_s=wagon.completed_s,
                tardiness_s=max(0.0, (wagon.completed_s if wagon.completed_s is not None else followup_s)
                                - float(engine._wagon_due(wagon))),
                branches={
                    comp: dict(
                        outbound_arrival_s=branch.outbound_arrival_s,
                        service_start_s=branch.service_start_s,
                        service_end_s=branch.service_end_s,
                        returned_s=branch.returned_s,
                    ) for comp, branch in wagon.branches.items()
                },
                failed_assign_attempts=sum(
                    1 for row in active['dispatches'] if row['wagon'] == wid and not row['ok']
                ),
            )
    return dict(
        arm=arm,
        arm_spec=arm_cfg,
        config=session.v400_config_projection(),
        evaluation=evaluation.as_record(),
        wall_clock_s=round(wall_s, 4),
        peak_rss_mib=peak_rss_mib,
        v400_metrics=dict(engine._v400_metrics),
        compute_telemetry=dict(
            m4_replans=replans,
            m4_candidates_generated=int(m4.get('candidates_generated', 0)),
            m4_candidates_committed=m4_committed,
            m4_useful_replan_ratio=round(m4_committed / replans, 4) if replans else None,
            m4_rejection_reasons=dict(m4.get('rejection_reasons', {})),
            m4_eval_latency=_latency_summary(m4.get('eval_latencies_ms', []), guard_ms=120.0),
            lns2_pbs_latency=_latency_summary(engine._v400_latencies_ms['lns2_pbs'], guard_ms=8.0),
            lns2_useful_commit_ratio=round(lns_committed / lns_triggered, 4) if lns_triggered else None,
            wink_tpg_latency=_latency_summary(engine._v400_latencies_ms['wink_tpg'], guard_ms=8.0),
            externality_latency=_latency_summary(engine._v400_latencies_ms['externality'], guard_ms=8.0),
        ),
        offered_wagons=offered_wagons,
        dispatch_total=len(active['dispatches']),
        dispatch_failed=sum(1 for row in active['dispatches'] if not row['ok']),
        first_20_dispatches=active['dispatches'][:20],
        tape_sha256=paired.digest(tape),
        _all_dispatches=active['dispatches'],
    )


def _first_divergence(rows_a, rows_b):
    for index, (left, right) in enumerate(zip(rows_a, rows_b)):
        if left != right:
            return dict(index=index, left=left, right=right)
    if len(rows_a) != len(rows_b):
        return dict(index=min(len(rows_a), len(rows_b)),
                    left=rows_a[len(rows_b)] if len(rows_a) > len(rows_b) else None,
                    right=rows_b[len(rows_a)] if len(rows_b) > len(rows_a) else None)
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--recipe', default='R1_19')
    parser.add_argument('--seed', type=int, default=10023)
    parser.add_argument('--window-s', type=int, default=1800)
    parser.add_argument('--followup-extra-s', type=int, default=10800)
    parser.add_argument('--arms', default=','.join(ARM_SPECS))
    parser.add_argument('--deterministic-budget', action='store_true', default=True)
    parser.add_argument('--wall-budget-only', action='store_true')
    parser.add_argument('--out-json', type=Path, required=True)
    args = parser.parse_args(argv)
    if args.recipe not in paired.RECIPES:
        parser.error(f'unknown recipe {args.recipe!r}')
    arms = tuple(a for a in args.arms.split(',') if a)
    if not arms or any(a not in ARM_SPECS for a in arms):
        parser.error(f'arms must be a subset of {tuple(ARM_SPECS)}')
    deterministic = not args.wall_budget_only
    followup_s = int(args.window_s) + int(args.followup_extra_s)
    results = {}
    raw_dispatches = {}
    for arm in arms:
        row = _trace_arm(args.recipe, args.seed, args.window_s, followup_s, arm,
                         deterministic_budget=deterministic)
        raw_dispatches[arm] = row.pop('_all_dispatches')
        results[arm] = row
        obj = row['evaluation']['objective']
        print(f"{arm:18s} wall={row['wall_clock_s']:5.2f}s status={row['evaluation']['constraint_status']:7s} "
              f"comp={obj['completed_orders']} tard={obj['weighted_tardiness_s']:7.1f}s "
              f"exp={obj['order_exposure_seconds']:7.1f}s")

    divergences = {}
    pairs = [('B0_legacy', 'B1_price_coupled'), ('B1_price_coupled', 'B1_plus_V5'),
             ('B1_price_coupled', 'B2_full_coupled'), ('B0_safety', 'B1_price_only')]
    for left, right in pairs:
        if left in raw_dispatches and right in raw_dispatches:
            divergences[f'{left}__vs__{right}'] = _first_divergence(
                raw_dispatches[left], raw_dispatches[right]
            )

    sources = (
        'tools/trace_stage_bplus.py',
        'amr_sched/unified_runtime/rf_mars_engine.py',
        'amr_sched/unified_runtime/cvcr_bridge.py',
        'amr_sched/unified_runtime/objective_contract.py',
        'amr_sched/unified_runtime/v400_config.py',
    )
    report = dict(
        tool='stage_bplus_general_causal_trace',
        status='DIAGNOSTIC_TRACE_NOT_CONFIRMATORY',
        recipe=args.recipe,
        seed=args.seed,
        window_s=args.window_s,
        followup_s=followup_s,
        deterministic_v400_budget=deterministic,
        environment=dict(
            platform=platform.platform(),
            python=sys.version.split()[0],
            processor=platform.processor(),
        ),
        exogenous_tape_sha256=next(iter(results.values()))['tape_sha256'],
        source_sha256={name: sha256((ROOT / name).read_bytes()).hexdigest() for name in sources},
        arms=results,
        first_divergences=divergences,
    )
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
