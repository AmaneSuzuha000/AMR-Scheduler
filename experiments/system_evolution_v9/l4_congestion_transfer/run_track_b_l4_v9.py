"""DEV calibration, checkpoint registration, and paired RF-MARS confirmation."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from ctypes import CDLL, POINTER, c_double, c_int
from hashlib import sha256
import json
from math import ceil
import os
from pathlib import Path
from random import Random
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

sys.dont_write_bytecode = True
for key in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ[key] = '1'
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
V8 = ROOT / 'experiments/dual_track_v8/system_3layer_integration'
sys.path[:0] = [str(ROOT), str(V8)]

import numpy as np
from scipy.stats import rankdata
from amr_sched.rf_mars.kitting_dag import DAY_S, make_workload
from amr_sched.rf_mars.traffic import sample_closures
from rf_mars_system_v8 import LABELS, check_contracts, i32, load_inputs, model

DEV = tuple(range(2001, 2021))
MARGIN = 9
MIX = (6, 16, 12)
SHAPE, MESO_GAIN, VALUE_GAIN = 1.6, 2., .5
TRAIN_FLOOR = 9.
FLOOR_GRID = (0., 3., 6., 9., 12., 15.)
FLOOR_RESERVE = 4.
PROTOCOL = HERE / 'protocol.md'
LOCK = HERE / 'registration.json'
CHECKPOINT = HERE / 'ca_sg_ladp_dev_weights.json'
OOD = tuple(range(8101, 8131))
FITS = tuple(range(5))
OPERATING = (112, 780, 55, 2100)
LABELS += tuple('heavy_background_done candidate_quotes candidate_unavailable positive_shadow trace_rows booking_overlap booking_blocked background_pending background_pending_age_s heavy_background_offered'.split())
FEATURES = tuple('start duration admission corridor_load reverse_exposure meso_toll heavy heavy_exposure opportunity join tail spread variance progress rescue wagon_age background bg_credit age slack day_phase'.split())
DIM = len(FEATURES)
FULL, NOMESO, ZERO, OR = 26, 10, 6, 2
EMPTY = np.zeros(DIM, dtype=np.float64)
KERNEL = HERE / 'workshop_ca_ladp.cpp'


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode()


def digest(raw):
    return sha256(raw).hexdigest()


@contextmanager
def native():
    with TemporaryDirectory(dir=HERE, prefix='native_') as name:
        tmp = Path(name)
        shutil.copyfile(KERNEL, tmp / 'workshop.cpp')
        dll = tmp / 'workshop.dll'
        env = {**os.environ, 'TEMP': '.', 'TMP': '.', 'TMPDIR': '.'}
        subprocess.run(['g++', '-std=c++17', '-O3', '-fno-fast-math', '-save-temps=obj', '-shared', '-static',
                        '-static-libgcc', '-static-libstdc++', 'workshop.cpp', '-o', dll.name],
                       cwd=tmp, env=env, check=True)
        w = CDLL(str(dll))
        ip = np.ctypeslib.ndpointer(dtype=np.int32, flags='C_CONTIGUOUS')
        dp = np.ctypeslib.ndpointer(dtype=np.float64, flags='C_CONTIGUOUS')
        lp = np.ctypeslib.ndpointer(dtype=np.int64, flags='C_CONTIGUOUS')
        w.init_model.argtypes = [c_int]*3 + [ip]*3
        w.init_model.restype = None
        w.init_corridors.argtypes = [c_int, ip]
        w.init_corridors.restype = None
        w.release_model.restype = None
        w.workshop_run.argtypes = [c_int]*6 + [ip]*5 + [dp] + [c_double]*4 + [lp, POINTER(c_double)]
        w.workshop_run.restype = None
        try:
            yield w
        finally:
            import _ctypes
            w.release_model()
            _ctypes.FreeLibrary(w._handle)


def tape(topology, ids, support, seed, arrivals, count, heavy_share, jitter):
    work = make_workload(seed*1000+arrivals, waves=8, wagons_per_wave=arrivals//8,
                         wave_period_s=10800, release_jitter_s=jitter)
    wag = i32([(w.release_s, w.disassembly_s, *w.service_s, w.assembly_s) for w in work.wagons])
    rng = Random(f'RF-MARS Track B {seed} {arrivals}')

    def delay():
        row = support[rng.randrange(len(support))]
        return ceil(row[-1]) if rng.random() < .35 else 0

    lag = i32([delay() for _ in range(8*len(wag))])
    releases = []
    for i in range(count):
        release = rng.randrange(i*DAY_S//count, (i+1)*DAY_S//count)
        b = rng.choices(range(4), weights=(heavy_share, (100-heavy_share)*2/9,
                                          (100-heavy_share)*2/9, (100-heavy_share)*5/9))[0]
        releases.append((release, b, rng.randrange(2), rng.randrange(2), delay()))
    bg = i32(releases)
    closures = i32([(ids[c.resource], c.start_s, c.end_s) for c in sample_closures(topology, seed, DAY_S)])
    mark = digest(wag.tobytes() + lag.tobytes() + bg.tobytes() + closures.tobytes())
    return wag, lag, bg, closures, mark


def episode(w, day, mix, arm, beta, dual, strength=0., gain=0., shape=0., record=False):
    wag, lag, bg, closures, _ = day
    out = np.zeros(len(LABELS), dtype=np.int64)
    trace = np.empty((DAY_S//30+1, DIM+2)) if record else None
    ptr = trace.ctypes.data_as(POINTER(c_double)) if record else None
    w.workshop_run(len(wag), len(bg), len(closures), 2, arm, sum(mix), wag, lag, bg,
                   closures, i32(mix), beta, dual, strength, gain, shape, out, ptr)
    return (out, trace[:out[60]].copy()) if record else out


def configure(w):
    top, ids, samples, route_sha = model(w, MARGIN)
    corridors = i32(sorted({ids[a.resource] for a in top.arcs
                           if a.source.startswith('aisle_') and a.target.startswith('aisle_')}))
    w.init_corridors(len(corridors), corridors)
    return top, ids, route_sha, check_contracts(samples, MARGIN), len(corridors)


def run_days(pool, w, days, arm, beta=EMPTY, dual=0., strength=0., gain=0., shape=0., record=False):
    return list(pool.map(lambda d: episode(w, d, MIX, arm, beta, dual, strength, gain, shape, record), days))


def summary(rows):
    a = np.asarray(rows)
    return np.round([a[:,0].mean(), (a[:,2]/a[:,1]).mean()*100, a[:,13].mean(), a[:,56].mean(),
                     (a[:,3]/a[:,23]).mean()/60, a[:,59].mean()], 3).tolist()


def td_update(beta, trace):
    previous, following = trace[:-1], trace[1:]
    ticks = np.diff(trace[:,0])/30.
    rewards = np.diff(trace[:,1]) - .5*ticks
    discounts = .97 ** ticks
    eligibility = np.zeros_like(beta)
    carry = 0.
    for old, new, reward, discount in zip(previous[:,2:], following[:,2:], rewards, discounts):
        eligibility = carry*eligibility + old
        delta = reward + (discount*new-old) @ beta
        beta += .012*(np.clip(delta, -8., 8.)*eligibility - .02*beta)
        np.clip(beta, -10., 10., out=beta)
        carry = .75*discount


def fit(w, days, fit_seed, floor, strength, gain, shape):
    rng = np.random.default_rng(fit_seed)
    beta = rng.normal(0., .12, DIM)
    initial = beta.copy()
    for _ in range(3):
        for i in rng.permutation(len(days)):
            _, trace = episode(w, days[i], MIX, FULL, beta, floor, strength, gain, shape, record=True)
            td_update(beta, trace)
    return {'fit_seed': fit_seed, 'initial_weights': initial.tolist(), 'weights': beta.tolist()}


def explore(w, top, ids, support, beta, dual, pool):
    days = [tape(top, ids, support, s, *OPERATING) for s in DEV]
    print('OR', summary(run_days(pool, w, days, OR)), 'ZERO',
          summary(run_days(pool, w, days, ZERO, beta, dual)), flush=True)
    for shape, gain, strength in ((.8, 4., .35), (1.6, 2., .5), (1.6, 4., .5), (2.4, 4., .5)):
        for floor in (6., 9., 12.):
            models = list(pool.map(lambda i: fit(w, days, i, floor, strength, gain, shape), range(2)))
            weights = [np.array(m['weights']) for m in models]
            full = [r for b in weights for r in run_days(pool,w,days,FULL,b,floor,strength,gain,shape)]
            zero = [r for b in weights for r in run_days(pool,w,days,NOMESO,b,floor,strength,gain,shape)]
            print(shape, gain, strength, floor, summary(full), summary(zero),
                  np.round(weights[0][[0,1,2,5,13,14,16,17]], 3).tolist(), flush=True)


def calibrate(w, top, ids, support, beta, pool):
    for h in (4, 5, 6):
        for count in (600, 780, 960, 1140, 1320):
            config = (112, count, 55, 2100)
            mix = (h, 16, 34-16-h)
            days = [tape(top, ids, support, s, *config) for s in DEV]
            rows = np.asarray(list(pool.map(lambda d: episode(w, d, mix, 2, beta, 0), days)))
            metrics = [rows[:,0].mean(), (rows[:,2]/rows[:,1]).mean()*100, rows[:,13].mean(),
                       rows[:,44].mean()/(h*DAY_S)*100, rows[:,29].mean()/DAY_S/2*100]
            print(mix, config, np.round(metrics, 3).tolist(), flush=True)


def train(w, days, pool):
    base = run_days(pool, w, days, OR)
    training = list(pool.map(lambda i: fit(w, days, i, TRAIN_FLOOR, VALUE_GAIN, MESO_GAIN, SHAPE), FITS))
    floor_rows = []
    for floor in FLOOR_GRID:
        design = [(day, np.asarray(check['weights'])) for check in training for day in days]
        rows = np.asarray(list(pool.map(lambda pair: episode(w, pair[0], MIX, FULL, pair[1],
                                                            floor, VALUE_GAIN, MESO_GAIN, SHAPE), design)))
        floor_rows.append({'dual': floor, 'kpis': summary(rows),
                           'bg_delta': float(rows[:,13].mean()-np.mean([r[13] for r in base]))})
    selected = next((row for row in floor_rows if row['bg_delta'] >= FLOOR_RESERVE), None)
    assert selected is not None, 'DEV background floor calibration failed'
    return {'dev_seeds': DEV, 'dev_tape_sha256': [day[-1] for day in days],
            'feature_order': FEATURES, 'fits': training, 'training_floor': TRAIN_FLOOR,
            'floor_grid': floor_rows, 'lambda_bg': selected['dual'],
            'calibration_kpi_order': ['wagons', 'compliance_pp', 'background', 'heavy_background',
                                      'kit_minutes', 'positive_shadow_quotes'],
            'analytical_OR': summary(base), 'reserve_background_jobs': FLOOR_RESERVE,
            'shape': SHAPE, 'meso_gain': MESO_GAIN, 'value_gain': VALUE_GAIN}


ARMS = {'Analytical_OR': OR, 'ZeroShot_SG_LADP': ZERO, 'CA_SG_LADP_NoMeso': NOMESO,
        'CA_SG_LADP_Meso': FULL, 'Coupled_Analytical_Meso': FULL}
METRICS = {
    'wagons': lambda r: r['completed'],
    'completion_pp': lambda r: 100*r['completed']/OPERATING[0],
    'compliance_pp': lambda r: 100*r['ontime']/r['eligible'],
    'background': lambda r: r['background_done'],
    'heavy_background': lambda r: r['heavy_background_done'],
    'heavy_misallocation_pp': lambda r: 100*r['heavy_penalized']/r['heavy_starts'],
    'kitting_min': lambda r: r['kit_s']/r['kit_n']/60,
    'p95_h': lambda r: r['turnaround_p95_s']/3600,
    'heavy_occupied_pp': lambda r: 100*r['heavy_s']/(MIX[0]*DAY_S),
    'assembly_busy_pp': lambda r: 100*r['bay_busy5']/(2*DAY_S),
    'wip': lambda r: r['wip_area_s']/DAY_S,
    'boundary_wip': lambda r: r['boundary_area_s']/DAY_S,
    'reverse_queue_min': lambda r: r['reverse_wait_s']/r['reverse_admitted']/60,
    'background_pending': lambda r: r['background_pending'],
}
HYPOTHESES = {
    'H1': ('Analytical_OR', 'wagons', 1),
    'H2': ('Analytical_OR', 'compliance_pp', 1),
    'H3': ('ZeroShot_SG_LADP', 'compliance_pp', 1),
    'H4': ('CA_SG_LADP_NoMeso', 'compliance_pp', 1),
}
AUDITS = ('illegal', 'resource_overlap', 'blocked_overlap', 'precedence', 'bay_overlaps',
          'booking_overlap', 'booking_blocked')


def signed_rank(delta):
    delta = np.round(delta, 12)
    delta = delta[delta != 0]
    rank = (2*rankdata(np.abs(delta))).astype(int)
    observed = int(rank[delta > 0].sum())
    total = int(rank.sum())
    counts = Counter({0: 1})
    for value in rank:
        counts.update({int(t+value): n for t, n in counts.items()})
    distance = abs(2*observed-total)
    p = sum(n for t, n in counts.items() if abs(2*t-total) >= distance) / (1 << len(delta))
    return {'p_exact': p, 'n_nonzero': len(delta), 'w_plus': observed/2}


def interval(delta, samples):
    lo, hi = np.quantile(delta[samples].mean(axis=1), [.025, .975])
    return {'mean': float(delta.mean()), 'ci95': [float(lo), float(hi)]}


def evaluate(w, days, checkpoint, beta, dual, pool):
    design = []
    for arm, code in ARMS.items():
        for check in checkpoint['fits'] if arm.startswith('CA_') else [None]:
            for seed, day in zip(OOD, days):
                if check is not None:
                    params = (np.asarray(check['weights']), checkpoint['lambda_bg'], VALUE_GAIN, MESO_GAIN, SHAPE)
                elif code == ZERO:
                    params = (beta, dual, 0., 0., 0.)
                elif arm == 'Coupled_Analytical_Meso':
                    params = (EMPTY, checkpoint['lambda_bg'], 0., MESO_GAIN, SHAPE)
                else:
                    params = (EMPTY, 0., 0., 0., 0.)
                design.append((seed, arm, code, check['fit_seed'] if check else None, day, params))

    def one(spec):
        seed, arm, code, fit_seed, day, params = spec
        counters = dict(zip(LABELS, map(int, episode(w, day, MIX, code, *params)), strict=True))
        assert all(counters[k] == 0 for k in AUDITS)
        assert counters['wip_area_s'] == counters['wip_event_area_s']
        assert counters['wip_area_s'] == counters['turnaround_sum_s']+counters['boundary_area_s']
        return {'seed': seed, 'arm': arm, 'fit_seed': fit_seed, 'counts': counters}

    return list(pool.map(one, design))


def analyze(rows):
    indices = np.random.default_rng(913010).integers(0, len(OOD), size=(10000, len(OOD)))
    tables, daily = {}, {}
    for arm in ARMS:
        selected = [row['counts'] for row in rows if row['arm'] == arm]
        tables[arm], daily[arm] = {}, {}
        for metric, formula in METRICS.items():
            matrix = np.array([formula(r) for r in selected]).reshape(-1, len(OOD))
            means = matrix.mean(axis=0)
            daily[arm][metric] = means
            tables[arm][metric] = {'mean': float(means.mean()),
                                   'fit_mean_sd': float(matrix.mean(axis=1).std(ddof=1)) if len(matrix)>1 else None,
                                   'fit_means': matrix.mean(axis=1).tolist()}
    full = daily['CA_SG_LADP_Meso']
    tests = {}
    for name, (against, metric, direction) in HYPOTHESES.items():
        delta = np.round(full[metric] - daily[against][metric], 12)
        tests[name] = {'against': against, 'metric': metric, 'differences': delta.tolist(),
                       **signed_rank(delta), **interval(delta, indices)}
    adjusted = 0.
    for i, name in enumerate(sorted(tests, key=lambda k: tests[k]['p_exact'])):
        test = tests[name]
        adjusted = max(adjusted, min(1., (len(tests)-i)*test['p_exact']))
        test['p_holm'] = adjusted
        test['supported'] = adjusted <= .05 and test['mean']*HYPOTHESES[name][2] > 0
    monitors = {arm: {metric: interval(full[metric]-daily[arm][metric], indices) for metric in METRICS}
                for arm in ('Analytical_OR', 'CA_SG_LADP_NoMeso', 'Coupled_Analytical_Meso')}
    bg = monitors['Analytical_OR']['background']
    return {'arms': tables, 'hypotheses': tests, 'paired_monitors': monitors,
            'background_floor': {**bg, 'margin_tasks': 0, 'supported': bg['ci95'][0] >= 0},
            'audits': {arm: {k: sum(r['counts'][k] for r in rows if r['arm']==arm) for k in AUDITS}
                       for arm in ARMS}}


def sources():
    rels = ('amr_sched/rf_mars/topologies.py', 'amr_sched/rf_mars/schema.py',
            'amr_sched/rf_mars/hetero_fleet.py', 'amr_sched/rf_mars/kitting_dag.py',
            'amr_sched/rf_mars/traffic.py', 'amr_sched/mesoteflow/core.py')
    paths = [PROTOCOL, KERNEL, Path(__file__).resolve(), V8/'rf_mars_system_v8.py', V8/'contracts.py',
             V8/'l2_delay_calibration_720.json',
             V8.parent/'l4_structure_adp/sg_ladp_dev_weights.json', V8.parent/'l4_structure_adp/registration.json',
             *(ROOT/r for r in rels)]
    upstream = V8.parent/'l2_dropout_filtering/result.json'
    if upstream.exists():
        paths.append(upstream)
    return {p.relative_to(ROOT).as_posix(): digest(p.read_bytes().replace(b'\r\n', b'\n')) for p in paths}


def build_and_run(confirm, locked):
    support, beta, dual = load_inputs()
    with native() as w, ThreadPoolExecutor(max_workers=20) as pool:
        top, ids, route_sha, checks, n_corridors = configure(w)
        dev = [tape(top, ids, support, s, *OPERATING) for s in DEV]
        trained = train(w, dev, pool)
        if not confirm:
            return trained
        assert canonical(trained) == CHECKPOINT.read_bytes().replace(b'\r\n', b'\n') and digest(canonical(trained)) == locked['checkpoint_sha256']
        days = [tape(top, ids, support, s, *OPERATING) for s in OOD]
        rows = evaluate(w, days, trained, beta, dual, pool)
    return {'stage': 'l4_congestion_transfer', 'registration': locked,
            'route_pack_sha256': route_sha, 'schema_contract_checks': checks, 'corridors': n_corridors,
            'operating': dict(zip(('wagons_per_day','background_per_day','heavy_background_weight_pct',
                                   'wagon_jitter_s'), OPERATING)), 'fleet_HML': MIX,
            'dev': trained, 'ood_seeds': OOD, 'tape_sha256': dict(zip(OOD, [day[-1] for day in days])),
            'rows': rows, **analyze(rows)}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    dev = cli.add_mutually_exclusive_group()
    dev.add_argument('--calibrate', action='store_true')
    dev.add_argument('--explore-dev', action='store_true')
    dev.add_argument('--freeze-dev', action='store_true')
    args = cli.parse_args()
    start = perf_counter()
    if args.calibrate or args.explore_dev:
        support, beta, dual = load_inputs()
        with native() as w, ThreadPoolExecutor(max_workers=20) as pool:
            top, ids, _, _, _ = configure(w)
            if args.calibrate:
                calibrate(w, top, ids, support, beta, pool)
            else:
                explore(w, top, ids, support, beta, dual, pool)
        return
    hashes = sources()
    if args.freeze_dev:
        assert not LOCK.exists() and not CHECKPOINT.exists(), 'DEV already frozen'
        checkpoint = build_and_run(False, None)
        raw = canonical(checkpoint)
        CHECKPOINT.write_bytes(raw)
        locked = {'sources_sha256': hashes, 'checkpoint_sha256': digest(raw), 'fit_seeds': FITS,
                  'protocol_sha256': digest(PROTOCOL.read_bytes().replace(b'\r\n', b'\n'))}
        LOCK.write_bytes(canonical(locked))
        print('Registered protocol', locked['protocol_sha256'], 'checkpoint', locked['checkpoint_sha256'],
              'lambda_bg', checkpoint['lambda_bg'], flush=True)
        return
    locked = json.loads(LOCK.read_bytes())
    assert hashes == locked['sources_sha256'] and digest(CHECKPOINT.read_bytes().replace(b'\r\n', b'\n')) == locked['checkpoint_sha256']
    outputs = []
    elapsed = []
    for i in (1, 2):
        before = perf_counter()
        payload = build_and_run(True, locked)
        outputs.append(canonical(payload))
        elapsed.append(perf_counter()-before)
        print(f'Pass {i}: {len(payload["rows"])} paired-day arm runs, {elapsed[-1]:.2f} s, {digest(outputs[-1])}', flush=True)
    assert outputs[0] == outputs[1] and sources() == hashes
    payload['verification'] = {'untimed_sha256': digest(outputs[0]), 'matched': True,
                               'seconds_per_pass': elapsed, 'total_s': perf_counter()-start}
    assert payload['verification']['total_s'] <= 90
    (HERE/'result.json').write_bytes(canonical(payload))
    from render_track_b_report import render
    render(payload, HERE/'report.md')


if __name__ == '__main__':
    main()
