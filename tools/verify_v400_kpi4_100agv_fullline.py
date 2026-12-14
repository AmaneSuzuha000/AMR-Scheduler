"""v4.0.0 KPI-4: honest 100-AGV full-line harness on the proven Workshop-F configuration.

The harness runs one committed engine/session timeline per seed with the canonical
``non_nested_5class`` manifest, strict-causal WMS and physical ASRS dispatch. Every
reported figure is read back from the committed engine / subline tracker state after
the last tick; nothing is estimated, extrapolated or fabricated. Observation is
read-only: ``actuation_enabled`` stays ``False`` for every frame.

Usage::

    python -B tools/verify_v400_kpi4_100agv_fullline.py --seeds 0,1,2,3,4 \
        --horizon-s 86400 --tick-s 30 --fleet-size 100 \
        --scenario Workshop-F --enable-v400 --out-json <path>

The tool never writes tracked repository files; ``--out-json`` is caller-supplied.
Exit code is non-zero only when a hard evidence invariant fails (wrong fleet size,
collisions, deadlocks, reservation conflicts, non-finite latency, actuation on).
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import os
for _blas_var in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ.setdefault(_blas_var, '1')
import sys
from collections import Counter
from hashlib import sha256
from math import ceil, isfinite
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import UnifiedSession
from amr_sched.unified_runtime.order_release import build_release_workload
from amr_sched.unified_runtime.shift_takt import ShiftCalendar


SCHEMA_VERSION = 'v400-kpi4-100agv-fullline/1'
FLEET_MODEL = 'non_nested_5class'
MODEL_PRESET = 'M2-Std'
STARVATION_S = 600.0
BRANCH_SUBLINES = ('bogie', 'wheelset', 'coupler', 'brake_valve')
ASRS_SUBLINE = 'asrs_warehouse'

#: Proven 100-AGV Workshop-F manifest: four classes, 100 units, full branch coverage.
BASE_MANIFEST: dict[str, int] = {
    'Universal_Heavy_AGV': 20,
    'Wheelset_AGV': 24,
    'Flex_Medium_AGV': 24,
    'Light': 32,
}
MANIFEST_ORDER = tuple(BASE_MANIFEST)


def scaled_manifest(fleet_size: int) -> dict[str, int]:
    """Scale the proven manifest to ``fleet_size`` with deterministic largest-remainder rounding."""
    base_total = sum(BASE_MANIFEST.values())
    if fleet_size == base_total:
        return dict(BASE_MANIFEST)
    exact = {name: BASE_MANIFEST[name] * fleet_size / base_total for name in MANIFEST_ORDER}
    counts = {name: int(exact[name] // 1) for name in MANIFEST_ORDER}
    remainder = fleet_size - sum(counts.values())
    ranked = sorted(MANIFEST_ORDER, key=lambda name: (-(exact[name] - counts[name]), name))
    for name in ranked[:remainder]:
        counts[name] += 1
    # The manifest must still cover every non-nested branch class after scaling.
    for name in ranked:
        if counts[name] < 1 and fleet_size >= len(MANIFEST_ORDER):
            donor = max(MANIFEST_ORDER, key=lambda other: (counts[other], other))
            if counts[donor] > 1:
                counts[donor] -= 1
                counts[name] += 1
    if sum(counts.values()) != fleet_size or min(counts.values()) < 1:
        raise ValueError(f'cannot scale the proven manifest to {fleet_size} AGVs')
    return {name: counts[name] for name in MANIFEST_ORDER}


def nearest_rank(values: list[float], quantile: float) -> float:
    """Nearest-rank percentile (no interpolation, no smoothing)."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = min(len(ordered), max(1, ceil(quantile * len(ordered))))
    return round(float(ordered[rank - 1]), 6)


def latency_stats(samples_ms: list[float]) -> dict[str, float]:
    return {'p50': nearest_rank(samples_ms, 0.50),
            'p95': nearest_rank(samples_ms, 0.95),
            'max': round(max(samples_ms), 6) if samples_ms else 0.0}


def _workload(seed: int, args) -> object:
    horizon = int(args.horizon_s)
    daily = max(4, min(120, int(round(args.fleet_size * 0.5))))
    days = max(1, int(ceil(horizon / 86_400)))
    return build_release_workload(seed, policy='uniform_1x', daily_wagons=daily, days=days)


def _session(seed: int, args, manifest: dict[str, int]) -> UnifiedSession:
    horizon = int(args.horizon_s)
    # The authored shift calendar only accepts 8/16/20/24 hour shifts; pick the smallest
    # authored shift that still covers the requested horizon.
    hours = 24 if horizon >= 22 * 3600 else 8
    session = UnifiedSession.from_preset(
        f'v400-kpi4-{args.scenario}-{seed}', args.scenario, preset=MODEL_PRESET,
        workload=_workload(seed, args),
        config=RunConfig(seed=seed, fleet_size=int(args.fleet_size), horizon_s=horizon),
        tick_s=float(args.tick_s), frame_retention=1,
        shift_calendar=ShiftCalendar.preset(hours),
        fleet_model=FLEET_MODEL, fleet_mix_override=dict(manifest),
        asrs_physical_dispatch=True, wms_inventory_mode='strict_causal',
        enable_r3_runtime=bool(args.enable_v400),
    )
    # Enable synchronous per-reservation exclusive-lease auditing across every micro-event.
    session._engine.calendar.audit_exclusive = True
    return session


def _starved_jobs(engine, threshold_s: float = STARVATION_S) -> int:
    """Count every released job whose release-to-dispatch wait already exceeds the threshold.

    Unfinished pending jobs count with ``now`` as their observed wait end, so a job that is
    still waiting after ``threshold_s`` cannot be hidden by the absence of a delivery time.
    """
    now = float(engine.now)
    count = 0
    for job in engine.jobs:
        released = float(job.released_s)
        if released > now:
            continue
        if job.assigned_s is not None:
            end = float(job.assigned_s)
        elif job.delivered_s is not None:
            end = float(job.delivered_s)
        else:
            end = now
        if end - released > threshold_s:
            count += 1
    return count


def _kpis(session: UnifiedSession, seed: int, manifest: dict[str, int], latency_ms: list[float]) -> dict:
    engine = session._engine
    tracker = session.subline_tracker.to_dict()
    sublines = tracker['sublines']
    observed = Counter(agent.vehicle.name for agent in engine.agents)
    observed_counts = {name: int(observed.get(name, 0)) for name in manifest}
    accounting = engine.event_time_accounting()
    collisions = int(engine.collisions) + int(engine.headway_violations)
    reservation_conflicts = int(engine.exclusive_violations)
    deadlocks = len(engine.monitor.closed)
    agv_cross = int(tracker['cross_line_agv_transfers'])
    manual_cross = int(tracker['cross_line_manual_transfers'])
    total_cross = agv_cross + manual_cross
    cross_line_agv_share = round(agv_cross / total_cross, 6) if total_cross else 0.0
    cross_line_ok = agv_cross > 0 and manual_cross == 0
    sublines_served = {name: int(sublines[name]['outbound_agv'] + sublines[name]['return_agv'])
                       for name in BRANCH_SUBLINES}
    sublines_served['asrs'] = int(sublines[ASRS_SUBLINE]['asrs_transfers'])
    latency = latency_stats(latency_ms)
    fleet_size = len(engine.agents)
    dispatched = sum(1 for agent in engine.agents if agent.legs > 0)
    completed_wagons = sum(1 for wagon in engine.wagons.values() if wagon.completed_s is not None)
    transports_completed = sum(1 for job in engine.jobs if job.delivered_s is not None)
    starvation = _starved_jobs(engine)
    actuation = bool(session.latest_frame.actuation_enabled)
    structural = (fleet_size == int(manifest_total(manifest)) and observed_counts == manifest
                  and not actuation and all(isfinite(latency[key]) for key in ('p50', 'p95', 'max'))
                  and latency_ms and collisions == 0 and reservation_conflicts == 0 and deadlocks == 0)
    productive = dispatched > 0 and transports_completed > 0 and completed_wagons > 0
    served_all = all(value > 0 for value in sublines_served.values())
    passed = bool(structural and productive and served_all and cross_line_ok)
    return {
        'seed': int(seed),
        'fleet_size': int(fleet_size),
        'class_counts': observed_counts,
        'dispatched_agvs': int(dispatched),
        'peak_concurrent_agvs': int(accounting['peak_busy_agvs']),
        'completed_wagons': int(completed_wagons),
        'transports_completed': int(transports_completed),
        'collisions': int(collisions),
        'reservation_conflicts': reservation_conflicts,
        'deadlocks': int(deadlocks),
        'starvation_gt_600s_count': int(starvation),
        'sublines_served': sublines_served,
        'cross_line_agv_share': cross_line_agv_share,
        'step_latency_ms': latency,
        'actuation_enabled': actuation,
        'passed': passed,
        'evidence': {
            'sim_time_s': round(float(engine.now), 6),
            'committed_frame_seq': int(session.latest_frame.frame_seq),
            'state_revision': int(session.latest_frame.state_revision),
            'steps_measured': len(latency_ms),
            'cross_line_agv_transfers': agv_cross,
            'cross_line_manual_transfers': manual_cross,
            'conflicting_occupancy': int(engine.collisions),
            'headway_violations': int(engine.headway_violations),
            'unresolved_internal_deadlocks': int(deadlocks),
            'observed_class_total': int(sum(observed_counts.values())),
            'workshop_f_group_policy': {'bogie': 'negative_accumulation/magnetic_particle',
                                        'wheelset': 'ultrasonic/magnetic_particle'},
        },
    }


def manifest_total(manifest: dict[str, int]) -> int:
    return int(sum(manifest.values()))


def run_seed(seed: int, args, manifest: dict[str, int]) -> dict:
    session = _session(seed, args, manifest)
    tick = float(args.tick_s)
    horizon = float(args.horizon_s)
    targets = []
    current = 0.0
    while current < horizon:
        current = min(horizon, current + tick)
        targets.append(current)
    samples: list[float] = []
    for target in targets:
        started = perf_counter()
        session.step_to(target)
        samples.append((perf_counter() - started) * 1000.0)
    return _kpis(session, seed, manifest, samples)


def config_digest(args, manifest: dict[str, int]) -> str:
    daily = max(4, min(120, int(round(args.fleet_size * 0.5))))
    payload = {
        'schema_version': SCHEMA_VERSION,
        'scenario': args.scenario,
        'fleet_size': int(args.fleet_size),
        'horizon_s': int(args.horizon_s),
        'tick_s': float(args.tick_s),
        'seeds': parse_seeds(args.seeds) if isinstance(args.seeds, str) else [int(seed) for seed in args.seeds],
        'fleet_model': FLEET_MODEL,
        'fleet_manifest': manifest,
        'model_preset': MODEL_PRESET,
        'asrs_physical_dispatch': True,
        'wms_inventory_mode': 'strict_causal',
        'enable_r3_runtime': bool(args.enable_v400),
        'actuation_enabled': False,
        'release_policy': 'uniform_1x',
        'daily_wagons': daily,
        'days': max(1, int(ceil(int(args.horizon_s) / 86_400))),
        'starvation_s': STARVATION_S,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return sha256(encoded.encode('utf-8')).hexdigest()


def parse_seeds(text: str) -> list[int]:
    seeds = []
    for chunk in str(text).split(','):
        chunk = chunk.strip()
        if not chunk:
            continue
        value = int(chunk)
        if value < 0:
            raise ValueError('seeds must be non-negative integers')
        seeds.append(value)
    if not seeds:
        raise ValueError('at least one seed is required')
    return seeds


def _run_seed_worker(payload: tuple) -> dict:
    seed, scenario, fleet_size, horizon_s, tick_s, enable_v400, manifest = payload
    ns = argparse.Namespace(
        scenario=scenario, fleet_size=fleet_size, horizon_s=horizon_s,
        tick_s=tick_s, enable_v400=enable_v400,
    )
    return run_seed(seed, ns, manifest)


def build_report(args) -> dict:
    manifest = scaled_manifest(int(args.fleet_size))
    seeds = parse_seeds(args.seeds)
    workers = max(1, min(int(getattr(args, 'workers', 5) or 1), len(seeds), os.cpu_count() or 1))
    if workers > 1 and len(seeds) > 1:
        tasks = [
            (seed, args.scenario, int(args.fleet_size), int(args.horizon_s),
             float(args.tick_s), bool(args.enable_v400), manifest)
            for seed in seeds
        ]
        with ProcessPoolExecutor(max_workers=workers) as pool:
            rows = list(pool.map(_run_seed_worker, tasks))
    else:
        rows = [run_seed(seed, args, manifest) for seed in seeds]
    all_pass = all(row['passed'] for row in rows)
    return {
        'schema_version': SCHEMA_VERSION,
        'scenario': args.scenario,
        'fleet_size': int(args.fleet_size),
        'horizon_s': int(args.horizon_s),
        'tick_s': float(args.tick_s),
        'fleet_manifest': manifest,
        'config_sha256': config_digest(args, manifest),
        'actuation_enabled': False,
        'seeds': rows,
        'all_seeds_pass': bool(all_pass),
    }


def hard_failures(report: dict) -> list[str]:
    problems = []
    for row in report['seeds']:
        label = f"seed {row['seed']}"
        if row['fleet_size'] != int(report['fleet_size']):
            problems.append(f'{label}: fleet_size {row["fleet_size"]}')
        if sum(row['class_counts'].values()) != row['fleet_size']:
            problems.append(f'{label}: observed class total {sum(row["class_counts"].values())}')
        if row['actuation_enabled']:
            problems.append(f'{label}: actuation_enabled leaked True')
        if row['collisions']:
            problems.append(f'{label}: collisions {row["collisions"]}')
        if row['reservation_conflicts']:
            problems.append(f'{label}: reservation_conflicts {row["reservation_conflicts"]}')
        if row['deadlocks']:
            problems.append(f'{label}: deadlocks {row["deadlocks"]}')
        for key in ('p50', 'p95', 'max'):
            if not isfinite(row['step_latency_ms'][key]) or row['step_latency_ms'][key] < 0:
                problems.append(f'{label}: latency {key} invalid')
        if row['step_latency_ms']['p50'] > row['step_latency_ms']['p95'] > row['step_latency_ms']['max']:
            problems.append(f'{label}: latency ordering inverted')
    return problems


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seeds', default='0,1,2,3,4')
    parser.add_argument('--horizon-s', type=int, default=86_400)
    parser.add_argument('--tick-s', type=float, default=30.0)
    parser.add_argument('--fleet-size', type=int, default=100)
    parser.add_argument('--scenario', default='Workshop-F')
    parser.add_argument('--enable-v400', action='store_true')
    parser.add_argument('--workers', type=int, default=5)
    parser.add_argument('--out-json', default=None)
    args = parser.parse_args(argv)
    if args.horizon_s < 1 or args.tick_s <= 0 or args.fleet_size < 2:
        parser.error('horizon_s, tick_s and fleet_size must be positive and finite')
    report = build_report(args)
    problems = hard_failures(report)
    encoded = json.dumps(report, indent=2, sort_keys=True, allow_nan=False)
    if args.out_json:
        target = Path(args.out_json)
        if target.parent and not target.parent.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(encoded + '\n', encoding='utf-8', newline='\n')
    else:
        sys.stdout.write(encoded + '\n')
    summary = {
        'scenario': report['scenario'], 'seeds': [row['seed'] for row in report['seeds']],
        'all_seeds_pass': report['all_seeds_pass'],
        'fleet_size': report['fleet_size'],
        'collisions': sum(row['collisions'] for row in report['seeds']),
        'deadlocks': sum(row['deadlocks'] for row in report['seeds']),
        'reservation_conflicts': sum(row['reservation_conflicts'] for row in report['seeds']),
        'instructions': problems,
    }
    sys.stderr.write('KPI-4 ' + json.dumps(summary, sort_keys=True) + '\n')
    return 0 if not problems else 1


if __name__ == '__main__':
    raise SystemExit(main())
