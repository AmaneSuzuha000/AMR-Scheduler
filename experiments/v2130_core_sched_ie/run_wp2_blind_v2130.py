"""Seal and execute the preregistered strict-A0 CoRe-Sched confirmation panels."""

from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import asdict, replace
from functools import lru_cache
from importlib.metadata import version
from itertools import product
import json
from math import comb, isfinite
import os
from pathlib import Path
from platform import python_version
import re
from statistics import mean
import subprocess
import sys
from tempfile import NamedTemporaryFile
from types import SimpleNamespace

if __package__ in {None, ''}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from amr_sched.algorithms.bmf_fj import non_nested_rf_fleet
from amr_sched.rf_mars.kitting_dag import Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.map_maturity import HIL_BOUNDARY
from amr_sched.unified_runtime.production_ceiling import compute_production_ceiling
from amr_sched.unified_runtime.session import UnifiedSession
from amr_sched.unified_runtime.shift_takt import ShiftCalendar
from experiments.v2120_scientific_breakthroughs.scoring_contract import (
    ARRIVAL_COMPLIANCE_NI_MARGIN, DEADLINE_S, score_production_run,
)
from experiments.v2120_scientific_breakthroughs.wp4_blind_protocol import NATIVE_OVERRIDES, _file_record
from experiments.v2120_scientific_breakthroughs.wp4_statistics import holm, paired_signed_rank
from experiments.v260_integrated_prod_logistics.run_p6_dynamic_shocks import install_shock, prepare_shock
from experiments.v2130_core_sched_ie.run_wp2_dev_ablation import (
    A0, CONFIG, FULL_HJ, GreedyRegistry, RAILWAY, REGIMES, SAFETY, STRATA, STRONG,
    _audit_a0, _live, _observations, _placement, _settings, build_workload, digest, scenario,
)
from experiments.v2120_scientific_breakthroughs.run_wp4_strict_a0_acceptance import CLASSIC, production_options

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
VERSION = '2.13.0'
FREEZE = 'p_v2130_algo_freeze.spec'
PROTOCOL = 'p_v2130_frozen_protocol.spec'
BLIND = 'p_v2130_blind_confirmation.json'
DEV = 'wp2_dev_ablation.json'
REPORT = 'V2130_CORE_SCHED_AND_IE_REPORT.md'
CHECKPOINTS = '.wp2_blind_checkpoints'
HARDWARE = dict(hardware_boundary=HIL_BOUNDARY, actuation_enabled=False)
NATIVES = (
    'crates/adaptive_traffic_core/target/release/adaptive_traffic_core.dll',
    'crates/target/release/reservation_core.dll',
    'crates/target/release/spacetime_planner.dll',
)
BLIND_SEEDS = tuple(range(13101, 13121))
SMOKE_SEEDS = (21301,)
GOVERNOR, FULL = 'G4_CoRe_Joint', 'G4b_CoRe_Full'
VARIANTS = {GOVERNOR: 'S1_M1_Governor', FULL: 'S3_M1_M2_M3_Kitting'}
CORE_ARMS = (STRONG, FULL_HJ, GOVERNOR)
ALL_ARMS = (CLASSIC, *CORE_ARMS, FULL)
SHOCKS = ('S1_BogieBayOutage', 'S2_FleetAttrition20pct', 'S3_HeavyReworkSurge')
ENDPOINTS = (
    ('completed_wagons', 1, 0.),
    ('within_3h_from_arrival_rate', 1, ARRIVAL_COMPLIANCE_NI_MARGIN),
    ('restricted_turnaround_from_arrival_s', -1, 0.),
)


EXECUTABLE_PREFIXES = (
    'amr_sched/', 'scenes/', 'crates/', 'tools/',
    'experiments/v2130_core_sched_ie/', 'experiments/v2120_scientific_breakthroughs/',
    'experiments/v2110_fixed_layout_cross_topo/', 'experiments/v260_integrated_prod_logistics/',
    'experiments/v280_high_concurrency_traffic/',
)
EXECUTABLE_FILES = frozenset({'pyproject.toml', 'results/MANIFEST.json'})
EXCLUDED_PARTS = frozenset({
    'target', 'build', 'deps', 'incremental', 'examples', '.fingerprint', 'dist',
    'node_modules', '__pycache__', '.pytest_cache', CHECKPOINTS,
})


def _git_files(root, *args):
    output = subprocess.check_output(
        ['git', '-C', str(root), 'ls-files', '-z', *args],
        stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    return set(filter(None, output.decode('utf-8').split('\0')))


def algorithm_manifest(root=ROOT):
    """Fingerprint executable code, scenes, crates, experiment harness, native DLLs, and dependency versions."""
    root = Path(root)
    project = (root / 'pyproject.toml').read_text(encoding='utf-8').split('[project]', 1)[1].split('\n[', 1)[0]
    if re.search(r'^version\s*=\s*"' + re.escape(VERSION) + r'"\s*$', project, re.MULTILINE) is None:
        raise ValueError(f'Algorithm freeze requires project version {VERSION}')

    def included(name):
        parts = Path(name).parts
        if Path(name).name in {FREEZE, PROTOCOL, BLIND, REPORT} or EXCLUDED_PARTS.intersection(parts):
            return False
        if name in EXECUTABLE_FILES or name == f'experiments/v2130_core_sched_ie/{DEV}':
            return True
        if name.startswith('experiments/'):
            return name.startswith(EXECUTABLE_PREFIXES) and name.endswith('.py')
        return name.startswith(EXECUTABLE_PREFIXES)

    candidates = _git_files(root, '--cached') | _git_files(root, '--others', '--exclude-standard')
    files = {name: _file_record(root / name) for name in sorted(candidates) if included(name) and (root / name).is_file()}
    for name in NATIVES:
        files[name] = _file_record(root / name)
    overrides = {}
    for key, native in zip(NATIVE_OVERRIDES, NATIVES[1:]):
        if path := os.environ.get(key):
            record = _file_record(Path(path))
            if record != files[native]:
                raise ValueError(f'{key} differs from the sealed release DLL')
            overrides[key] = record
    payload = dict(schema='amr.v2130.wp2.algorithm_manifest.v1', version=VERSION, files=dict(sorted(files.items())),
                   native_overrides=overrides, versions={'python': python_version(), **{
                       name: version(name) for name in ('numpy', 'scipy', 'ortools')}}, **HARDWARE)
    return dict(payload, algorithm_sha256=digest(payload))


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    wire = json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + '\n'
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        stream.write(wire.encode('utf-8'))
        stream.flush()
        os.fsync(stream.fileno())
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def _read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def _seal(path, payload):
    if path.exists():
        if _read(path) != payload:
            raise ValueError(f'Sealed artifact differs from current inputs: {path.name}')
    else:
        _write(path, payload)
    return payload


def _verified_freeze(directory, root):
    observed = _read(directory / FREEZE)
    if observed != algorithm_manifest(root):
        raise ValueError('Algorithm inputs changed after freeze')
    return observed


def _panel(smoke):
    seeds = SMOKE_SEEDS if smoke else BLIND_SEEDS
    strata = (('R3_Cal', 20),) if smoke else STRATA
    cases = [dict(regime=regime, fleet=fleet, seed=seed, arm=arm, shock=shock)
             for shock, panel_strata, panel_seeds, arms in (
                 ('steady', strata, seeds, CORE_ARMS),
                 ('steady', strata, seeds[:10], (CLASSIC, FULL)),
                 *((shock, (('R3_Cal', 20),), seeds[:5], (*CORE_ARMS, FULL)) for shock in SHOCKS),
             ) for (regime, fleet), seed, arm in product(panel_strata, panel_seeds, arms)]
    return cases


def _protocol(freeze, smoke):
    assignments = _panel(smoke)
    payload = dict(schema='amr.v2130.wp2.frozen_protocol.v1', mode='SMOKE' if smoke else 'BLIND',
                   scenario=RAILWAY, version=VERSION, algorithm_sha256=freeze['algorithm_sha256'],
                   authority=A0, preset='M2-Ext', native_planar_cbf=True, workers=8, **HARDWARE,
                   arms=ALL_ARMS, core_variants=VARIANTS, controller_config=asdict(CONFIG),
                   observation=dict(shift='regime shift', followup_s=DEADLINE_S, cohort='half-open exogenous arrivals'),
                   shock_recipe=dict(start_s=21600, duration_s=7200, bogie_bays_offline=1, fleet_attrition_fraction=.2,
                                     heavy_added_wagons=8, forced_wheelset_rework_probability=.9),
                   inference=dict(alpha=.05, candidate=GOVERNOR, references=(STRONG, FULL_HJ),
                                  endpoints=[dict(metric=metric, favorable_direction=direction, margin=margin)
                                             for metric, direction, margin in ENDPOINTS],
                                  primary_family=('All steady stratum claims comparing G4_CoRe_Joint against '
                                                  'G2_StrongB0 and G3_FullHJ_SGM across the three registered endpoints'),
                                  sign_test='Exact one-sided paired sign test on margin-adjusted differences, omitting ties',
                                  sensitivity='Exact two-sided Wilcoxon on margin-adjusted differences, with Holm',
                                  secondary='Shock, Classic and full-variant contrasts are exploratory'),
                   ceilings='Paired nominal bay and trunk ceilings with identical arrivals and repair class overrides',
                   assignments=assignments, assignment_count=len(assignments))
    wire = json.loads(json.dumps(payload))
    return dict(wire, protocol_sha256=digest(wire))


def _verified_protocol(directory, freeze, smoke):
    observed = _read(directory / PROTOCOL)
    if observed != _protocol(freeze, smoke):
        raise ValueError('Protocol differs from preregistered assignments or algorithm freeze')
    return observed


def validate_development(path, freeze):
    """Validate the sealed WP2 development evidence and its promoted variant."""
    key = (HERE.relative_to(ROOT) / DEV).as_posix()
    dev = _read(path)
    expected = freeze['files'][key]
    if (_file_record(path) != expected or dev['content_sha256'] != digest({k: v for k, v in dev.items() if k != 'content_sha256'})
            or dev.get('scope') != 'WP2-Dev' or dev.get('scenario') != RAILWAY or dev.get('authority') != A0
            or dev.get('preset') != 'M2-Ext' or dev.get('native_planar_cbf') is not True
            or dev.get('bound_inversions') != [] or dev.get('safety_totals') != dict.fromkeys(SAFETY, 0)
            or dev['promotion'].get('variant') != VARIANTS[GOVERNOR]
            or any(dev.get(key) != value for key, value in HARDWARE.items())):
        raise ValueError('WP2 development evidence failed custody or promotion validation')
    return dev


@lru_cache(maxsize=64)
def _workload_inputs(regime_id, n, seed, shock, smoke):
    regime = REGIMES['R1' if regime_id == 'R1_Mix' else regime_id]
    if regime_id == 'R1_Mix':
        regime = replace(regime, id=regime_id, class_mix='balanced')
    regime = replace(regime, agvs=n, fleet=dict(Counter(v.name for v in non_nested_rf_fleet(n))))
    if smoke:
        regime = replace(regime, shift_hours=8, wagons=8, release_span_hours=.25)
    if shock == 'steady':
        return regime, build_workload(seed, regime), {}, {}
    workload, overrides, trace = prepare_shock(seed, regime, shock)
    return regime, workload, overrides, trace


@lru_cache(maxsize=64)
def _ceiling(regime_id, n, seed, shock, smoke):
    regime, workload, overrides, _ = _workload_inputs(regime_id, n, seed, shock, smoke)
    return asdict(compute_production_ceiling(
        scenario(RAILWAY), workload, shift_hours=regime.shift_hours, bay_capacities_override=regime.bays,
        fleet_size=n, repair_class_mix=regime.class_mix, seed=seed,
        wagon_class_overrides=overrides.get('wagon_class_overrides')))


@lru_cache(maxsize=1)
def _registered_shield_sha256():
    session = UnifiedSession.from_preset(
        'wp2-shield', scenario(RAILWAY), preset='M2-Ext', workload=Workload(()), config=RunConfig(fleet_size=19),
        algorithm_registry=GreedyRegistry(), physical_feedback=True, reservation_backend='native',
        **production_options(STRONG),
    )
    return _live(session._engine, True)


def _run_assignment(case, smoke):
    if case not in _panel(smoke):
        raise ValueError('Assignment is outside the registered panel')
    regime_id, n, seed, shock, arm = (case[k] for k in ('regime', 'fleet', 'seed', 'shock', 'arm'))
    regime, workload, overrides, recipe = _workload_inputs(regime_id, n, seed, shock, smoke)
    spec = scenario(RAILWAY)
    window = regime.shift_hours * 3600
    followup = window + DEADLINE_S
    options = _settings(VARIANTS[arm], CONFIG) if arm in VARIANTS else production_options(arm)
    session = UnifiedSession.from_preset(
        'wp2-blind', spec, preset='M2-Ext', workload=workload, config=RunConfig(seed=seed, fleet_size=n, horizon_s=followup),
        tick_s=window, frame_retention=1, shift_calendar=ShiftCalendar.preset(regime.shift_hours),
        algorithm_registry=GreedyRegistry(), repair_class_mix=regime.class_mix, station_priority_mode='spt',
        bay_capacities_override=regime.bays, due_allowance_multiplier=regime.due_multiplier,
        fleet_model='non_nested_5class', physical_feedback=True, reservation_backend='native', **options, **overrides)
    engine = session._engine
    _audit_a0(spec, engine)
    shield = _live(engine, True)
    placement = _placement(engine, n)
    parking = engine._parking_audit
    placement.update(
        authored_berths=parking['authored_berths'], overflow_berths=parking['overflow_berths'],
        overflow_vehicles=parking['overflow_vehicles'],
        placed_vehicles=sum(berth['occupied_slots'] for berth in placement['parking_berth_occupancy'].values()),
    )
    trace = dict(recipe)
    if trace:
        install_shock(session, trace)
    frame = session.run(window)
    conserved = frame.state['mes_wms']['summary']['conservation_ok']
    motion = engine.event_time_accounting()
    joint = engine._core_sched_joint.audit() if engine._core_sched_joint else None
    if joint is not None:
        joint['replan_count'] = joint['replans']
    frame = session.run(followup)
    score = score_production_run(
        engine.wagons, engine._exogenous_arrivals, engine._wagon_admitted_s,
        {wid for wid, component in engine._rework_revealed if component == 'wheelset' and engine.has_class_rework(wid, component)},
        window_end_s=window, observed_through_s=followup)
    return dict(case, **score, **placement, **_observations(engine, shield, trace), **HARDWARE,
                shock_trace=trace, joint_at_shift=joint, reservation_wait_share=motion['reservation_wait_share'],
                demand_sha256=digest([asdict(wagon) for wagon in workload.wagons]),
                strict_conservation_ok=conserved and frame.state['mes_wms']['summary']['conservation_ok'],
                ceiling=_ceiling(regime_id, n, seed, shock, smoke))


def _checkpoint(protocol, case, row):
    payload = dict(protocol_sha256=protocol['protocol_sha256'], assignment=case, result=row)
    return dict(payload, checkpoint_sha256=digest(payload))


def _load_checkpoint(path, protocol, case):
    stored = _read(path)
    if stored != _checkpoint(protocol, case, stored['result']):
        raise ValueError(f'Corrupt checkpoint {path.name}')
    return stored['result']


def _comparison(rows, metric, direction, margin):
    pairs = [(seed, round(direction * (candidate[metric] - ref[metric]) - margin, 9), 0.)
             for seed, candidate, ref in rows]
    wins = sum(delta > 0 for _, delta, _ in pairs)
    misses = sum(delta < 0 for _, delta, _ in pairs)
    n = wins + misses
    raw_deltas = [round(direction * (candidate[metric] - ref[metric]), 9) for _, candidate, ref in rows]
    raw_wins = sum(delta > 0 for delta in raw_deltas)
    raw_losses = sum(delta < 0 for delta in raw_deltas)
    raw_n = raw_wins + raw_losses
    return dict(pairs=len(pairs), wins=wins, losses=misses, ties=len(pairs) - n,
                exact_p=sum(comb(n, k) for k in range(wins, n + 1)) / 2 ** n,
                raw_wins=raw_wins, raw_losses=raw_losses, raw_ties=len(pairs) - raw_n,
                raw_sign_p=sum(comb(raw_n, k) for k in range(raw_wins, raw_n + 1)) / 2 ** raw_n,
                mean_raw_delta=mean(candidate[metric] - ref[metric] for _, candidate, ref in rows),
                wilcoxon=paired_signed_rank(pairs))


def _inference(rows):
    groups = {}
    for row in rows:
        group = (row['shock'], row['regime'], row['fleet'])
        groups.setdefault(group, {}).setdefault(row['arm'], {})[row['seed']] = row
    claims = []
    for (shock, regime, fleet), by_arm in groups.items():
        for ref in (STRONG, FULL_HJ, CLASSIC, FULL):
            if ref not in by_arm:
                continue
            candidate = by_arm[GOVERNOR]
            paired = [(seed, candidate[seed], row) for seed, row in sorted(by_arm[ref].items())]
            for metric, direction, margin in ENDPOINTS:
                claims.append(dict(shock=shock, regime=regime, fleet=fleet, candidate=GOVERNOR, reference=ref,
                                   metric=metric, favorable_direction=direction, margin=margin,
                                   primary=shock == 'steady' and ref in (STRONG, FULL_HJ),
                                   **_comparison(paired, metric, direction, margin)))
    primary = [row for row in claims if row['primary']]
    holm(primary)
    holm([row['wilcoxon'] for row in primary])
    for row in primary:
        row['passed'] = row['holm_p'] <= .05
    return claims


def _nonnegative_number(value):
    return (type(value) is int or (isinstance(value, float) and isfinite(value))) and value >= 0


def _nonnegative_count(value):
    return type(value) is int and value >= 0


def _verify_ceiling(ceiling, arrivals, shift_hours):
    eligible = len(arrivals)
    if (ceiling['shift_hours'] != shift_hours or ceiling['deadline_s'] != DEADLINE_S or
            ceiling['exogenous_arrivals'] not in (arrivals, {str(wid): at for wid, at in arrivals.items()})):
        raise ValueError('Physical ceiling cohort or window mismatch')
    minimum_turnaround = ceiling['single_wagon_min_turnaround_s']
    if (minimum_turnaround.keys() not in (arrivals.keys(), {str(wid) for wid in arrivals}) or
            not all(_nonnegative_number(value) for value in minimum_turnaround.values())):
        raise ValueError('Invalid single-wagon ceiling certificate')
    bays = ceiling['bay_cuts']
    trunks = ceiling['trunk_cuts']
    windows = ceiling['deadline_window_cuts']
    trunk_work = ceiling['trunk_minimum_work_s']
    if (not bays or windows.keys() != bays.keys() or trunk_work.keys() != trunks.keys()
            or not all(_nonnegative_count(cut) and cut <= eligible for cut in bays.values())
            or not all(_nonnegative_count(cut) for cut in trunks.values())
            or not all(_nonnegative_number(capacity) and _nonnegative_number(work)
                       for capacity, work in trunk_work.values())
            or not all(_nonnegative_number(start) and _nonnegative_number(end) and start <= end
                       and _nonnegative_count(cut) and cut <= eligible for start, end, cut in windows.values())):
        raise ValueError('Invalid physical ceiling cuts')
    bay = min(bays.values())
    trunk = min(trunks.values(), default=eligible)
    expected = dict(bay_capacity_max_completed=bay, trunk_capacity_max_completed=trunk,
                    max_completed_wagons_ub=min(eligible, bay, trunk),
                    max_within_3h_from_arrival_ub=min(cut for _, _, cut in windows.values()))
    if any(not _nonnegative_count(ceiling[key]) or ceiling[key] != value for key, value in expected.items()):
        raise ValueError('Physical ceiling bounds disagree with their cuts')


def _verify_production_row(row, shift_hours):
    window_end = shift_hours * 3600
    observed_through = window_end + DEADLINE_S
    if (row['window_start_s'], row['window_end_s'], row['observed_through_s']) != (0, window_end, observed_through):
        raise ValueError('Invalid production window or observation cut')
    wagons, arrivals, admissions, rework = {}, {}, {}, set()
    for outcome in row['wagon_outcomes']:
        wid = outcome['wagon_id']
        if not _nonnegative_count(wid) or wid in arrivals or type(outcome['rework']) is not bool:
            raise ValueError(f'Invalid or duplicate wagon outcome for {wid}')
        arrival = outcome['arrival_s']
        admitted = outcome['admitted_s']
        start = outcome['disassembly_start_s']
        done = outcome['completed_s']
        if not _nonnegative_number(arrival) or any(
            at is not None and not _nonnegative_number(at) for at in (admitted, start, done)
        ):
            raise ValueError(f'Invalid milestone timestamp for wagon {wid}')
        arrivals[wid] = arrival
        if admitted is not None:
            admissions[wid] = admitted
        wagons[wid] = SimpleNamespace(completed_s=done, disassembly_start_s=start)
        if outcome['rework']:
            rework.add(wid)
    scored = score_production_run(wagons, arrivals, admissions, rework,
                                  window_end_s=window_end, observed_through_s=observed_through)
    if digest(scored) != digest({key: row[key] for key in scored}):
        raise ValueError('Production endpoints disagree with wagon outcomes')
    wait_share = row['reservation_wait_share']
    if not _nonnegative_number(wait_share) or wait_share > 1:
        raise ValueError('Invalid reservation wait share')
    _verify_ceiling(row['ceiling'], arrivals, shift_hours)


def confirmation_artifact(protocol, rows):
    """Validate complete paired evidence and recompute all registered inferences."""
    paired = {}
    safety = Counter(dict.fromkeys(SAFETY, 0))
    inversions = []
    smoke = protocol['mode'] == 'SMOKE'
    shield_sha256 = _registered_shield_sha256()
    m4_disabled = {arm for arm, variant in VARIANTS.items()
                   if not _settings(variant, CONFIG)['core_sched_config'].enable_joint_cvcr_search}
    for case, row in zip(protocol['assignments'], rows, strict=True):
        if any(row.get(key) != value for key, value in (case | HARDWARE).items()):
            raise ValueError('Evidence assignment or hardware boundary mismatch')
        joint = row['joint_at_shift']
        if (set(row['safety']) != set(SAFETY) or any(type(v) is not int or v < 0 for v in row['safety'].values())
                or not row['event_time_balance_ok'] or not row['strict_conservation_ok']
                or not 0 < row['eligible_planar_motion_steps'] <= row['cbf_evaluations']
                or (joint is not None) != (case['arm'] in VARIANTS)):
            raise ValueError(f'Missing safety or registered runtime evidence for {case}')
        regime, workload, _, _ = _workload_inputs(case['regime'], case['fleet'], case['seed'], case['shock'], smoke)
        if row.get('demand_sha256') != digest([asdict(wagon) for wagon in workload.wagons]):
            raise ValueError(f'Registered demand SHA-256 mismatch for {case}')
        if row.get('shield_sha256') != shield_sha256:
            raise ValueError(f'Registered planar shield SHA-256 mismatch for {case}')
        placement = dict(overflow_berths=0, overflow_vehicles=0, placed_vehicles=case['fleet'], authored_berths=24)
        if any(row.get(key) != value for key, value in placement.items()):
            raise ValueError(f'Invalid authored parking evidence for {case}')
        if case['arm'] in m4_disabled:
            replan_count = joint.get('replan_count')
            if type(replan_count) is not int or replan_count != 0 or joint.get('replans', replan_count) != replan_count:
                raise ValueError(f'Invalid M4 replan count for {case}')
        try:
            _verify_production_row(row, regime.shift_hours)
        except (KeyError, TypeError, OverflowError, ValueError) as exc:
            raise ValueError(f'Invalid production evidence for {case}: {exc}') from exc
        safety.update(row['safety'])
        ceiling = row['ceiling']
        pair_id = tuple(case[k] for k in ('regime', 'fleet', 'seed', 'shock'))
        signature = digest((row['demand_sha256'], row['shock_trace'], row['shield_sha256'], ceiling))
        if paired.setdefault(pair_id, signature) != signature:
            raise ValueError(f'Paired demand, shock, shield or ceiling mismatch for {pair_id}')
        if (row['completed_wagons'] > ceiling['max_completed_wagons_ub'] or
                row['within_3h_from_arrival_count'] > ceiling['max_within_3h_from_arrival_ub']):
            inversions.append(case)
    if inversions or any(safety.values()):
        raise ValueError(f'Confirmation safety or physical ceiling failed: {dict(safety)}, inversions={inversions}')
    payload = dict(schema='amr.v2130.wp2.blind_confirmation.v1', version=VERSION, mode=protocol['mode'],
                   algorithm_sha256=protocol['algorithm_sha256'], protocol_sha256=protocol['protocol_sha256'],
                   execution_count=len(rows), paired_cohort_count=len(paired), safety_totals=dict(safety),
                   bound_inversions=inversions, claims=_inference(rows), runs=rows, **HARDWARE)
    return dict(payload, content_sha256=digest(payload))


@contextmanager
def _execution_lock(directory):
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / 'execution.lock').open('a+b') as lock:
        if os.name == 'nt':
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def _execute(directory, root, protocol, workers, smoke):
    checkpoints = directory / CHECKPOINTS
    with _execution_lock(checkpoints):
        cases = protocol['assignments']
        paths = [checkpoints / (digest(case) + '.json') for case in cases]
        rows = [None] * len(cases)
        missing = []
        for i, (case, path) in enumerate(zip(cases, paths, strict=True)):
            if path.exists():
                rows[i] = _load_checkpoint(path, protocol, case)
            else:
                missing.append(i)
        if missing:
            with ProcessPoolExecutor(max_workers=workers) as pool:
                jobs = {pool.submit(_run_assignment, cases[i], smoke): i for i in missing}
                for future in as_completed(jobs):
                    i = jobs[future]
                    rows[i] = future.result()
                    _write(paths[i], _checkpoint(protocol, cases[i], rows[i]))
                    print(f'{len(cases) - len(jobs) + 1}/{len(cases)} {cases[i]}', flush=True)
                    del jobs[future]
        freeze = _verified_freeze(directory, root)
        _verified_protocol(directory, freeze, smoke)
        artifact = confirmation_artifact(protocol, rows)
        return _seal(directory / BLIND, json.loads(json.dumps(artifact)))


def main(argv=None):
    """Run a single custody stage or a separate temporary smoke confirmation."""
    parser = ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for flag in ('--algo-freeze', '--blind-seal', '--run-blind', '--smoke'):
        group.add_argument(flag, action='store_true')
    parser.add_argument('--workers', type=int, choices=(8,), default=8)
    parser.add_argument('--out-dir', type=Path)
    args = parser.parse_args(argv)
    directory = args.out_dir.resolve() if args.out_dir else HERE
    if args.smoke and (args.out_dir is None or directory == HERE or ROOT in directory.parents):
        parser.error('--smoke requires an --out-dir outside the repository')
    if not args.smoke and directory != HERE:
        parser.error('Production custody stages use the release experiment directory')
    if args.algo_freeze or args.smoke:
        freeze = _seal(directory / FREEZE, algorithm_manifest())
    else:
        freeze = _verified_freeze(directory, ROOT)
    if args.algo_freeze:
        print(freeze['algorithm_sha256'])
        return
    dev = validate_development(HERE / DEV, freeze)
    if args.smoke:
        # Preserve the exact frozen development artifact for finalizer smoke tests.
        (directory / DEV).write_bytes((HERE / DEV).read_bytes())
        assert dev['promotion']['variant'] == VARIANTS[GOVERNOR]
    if args.blind_seal or args.smoke:
        protocol = _seal(directory / PROTOCOL, _protocol(freeze, args.smoke))
    else:
        protocol = _verified_protocol(directory, freeze, False)
    if args.blind_seal:
        print(protocol['protocol_sha256'], protocol['assignment_count'])
        return
    artifact = _execute(directory, ROOT, protocol, args.workers if not args.smoke else 2, args.smoke)
    print(artifact['content_sha256'], artifact['execution_count'])


if __name__ == '__main__':
    main()
