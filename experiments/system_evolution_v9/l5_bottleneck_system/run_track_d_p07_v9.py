"""Build, calibrate on DEV, run paired RF-MARS days, and verify deterministic outputs."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from ctypes import CDLL, c_double, c_int
from dataclasses import dataclass
from hashlib import sha256
from itertools import product
import json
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
V9 = HERE.parent
ROOT = HERE.parents[2]
V8 = ROOT / 'experiments/dual_track_v8/system_3layer_integration'
sys.path[:0] = [str(ROOT), str(V8)]
import numpy as np
from scipy.special import logsumexp
from scipy.optimize import minimize
from scipy.stats import rankdata
from amr_sched.rf_mars.kitting_dag import make_workload
from amr_sched.rf_mars.traffic import sample_closures
from rf_mars_system_v8 import check_contracts, i32, model

DAY, EPOCH, GUARD = 86400, 900, 72
DEV = tuple(range(2001, 2021))
BLIND = tuple(range(8201, 8231))
TIERS = (60, 80, 96)
MAIN = (5, 7, 7, 2)
GRID = (*product((5, 10), (7, 14), (3, 7), (2, 3, 5)), (8, 11, 5, 3),
        (5, 6, 2, 1), (4, 7, 3, 2), *((h, 7, 3, 2) for h in (6, 7, 8, 9)),
        (13, 17, 9, 3), (15, 20, 9, 4), (18, 20, 10, 5))
COSTS = ((3., 1.8, 1., 8.), (2., 1.4, 1., 6.), (4.5, 2.2, 1., 12.))
ARMS = ('Static_000', 'Static_L3_Only', 'Static_111_AllOn', 'Reactive_Only', 'P07-BAPC')
CAPEX_ARMS = (0, 1, 2, 4)
LABELS = ('BAY_BOTTLENECK', 'TRAFFIC_BOTTLENECK', 'HEAVY_FLEET_BOTTLENECK',
          'DOCKING_RETRY_BOTTLENECK', 'UNBOUND_OR_TIED')
FEATURES = tuple(('bay_queue bay_max_util bay_queue_delta admit_reject_fraction reverse_queue reverse_delta '
                 'heavy_backlog_per_robot heavy_backlog_per_idle_plus_one heavy_idle_fraction '
                 'overrun_ewma retry_ewma excess_ewma planned_bay_work planned_closure_load '
                 'planned_heavy_ratio planned_dock_alarm').split())
METRICS = tuple(('completed on_time p95_s kit_s kit_n background heavy_background overruns raw_failures '
                 'retries raw_excess_ms handoff_attempts paced_checks alternate_port denial admission_wait_s '
                 'wip_s unfinished illegal physical_overlap blocked_overlap precedence bay_overlap guard_miss '
                 'lineage heavy_diversion retries_exhausted act_bay act_traffic act_heavy act_dock act_unbound').split())
ZERO = ('illegal', 'physical_overlap', 'blocked_overlap', 'precedence', 'bay_overlap', 'guard_miss', 'lineage')
SOURCE = HERE / 'p07_system_v9.cpp'
WORKSHOP = V9 / 'l4_congestion_transfer/workshop_ca_ladp.cpp'
CHECKPOINT = WORKSHOP.with_name('ca_sg_ladp_dev_weights.json')
CDF = V9 / 'l2_autonomous_docking/handoff_retry_cdf.json'
PROTOCOL = HERE / 'protocol.md'
LOCK = HERE / 'protocol.sha256'
SHIFTS = ('nominal', 'traffic', 'heavy', 'bay_or_dock')
WORST = (0, 30, 60)


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode()


def digest(data):
    return sha256(data).hexdigest()


def fingerprint(path):
    return digest(path.read_bytes().replace(b'\r\n', b'\n'))


def source_hashes():
    paths = (SOURCE, Path(__file__).resolve(), WORKSHOP, CHECKPOINT, WORKSHOP.with_name('registration.json'),
             CDF, V8 / 'workshop.cpp', V8 / 'rf_mars_system_v8.py', V8 / 'contracts.py',
             *(ROOT / 'amr_sched/rf_mars' / f'{name}.py' for name in
               ('topologies', 'traffic', 'kitting_dag', 'hetero_fleet', 'schema')))
    return {p.relative_to(ROOT).as_posix(): fingerprint(p) for p in paths}


def load_inputs():
    registered = json.loads(WORKSHOP.with_name('registration.json').read_bytes())
    assert registered['checkpoint_sha256'] == fingerprint(CHECKPOINT)
    assert registered['sources_sha256'][WORKSHOP.relative_to(ROOT).as_posix()] == fingerprint(WORKSHOP)
    ck = json.loads(CHECKPOINT.read_bytes())
    assert tuple(ck['dev_seeds']) == DEV and [r['fit_seed'] for r in ck['fits']] == registered['fit_seeds']
    beta = np.mean([r['weights'] for r in ck['fits']], axis=0)
    assert len(beta) == 21 and ck['feature_order'] == (
        'start duration admission corridor_load reverse_exposure meso_toll heavy heavy_exposure opportunity '
        'join tail spread variance progress rescue wagon_age background bg_credit age slack day_phase').split()
    data = json.loads(CDF.read_bytes())
    assert data['schema'] == 'track_c.handoff_retry_cdf.v1' and data['R_max'] == 3
    assert data['policy'] == 'AdaptiveServo_Dock'
    cols = data['sample_columns']
    d, r, f = (cols.index(k) for k in ('delta_t_realized_s', 'retries', 'verified'))
    record = {(x['vehicle_class'], x['regime']): x for x in data['strata']}
    table, offsets = [], [0]
    for cls, regime in product(('Heavy', 'Medium', 'Light'), ('nominal', 'noisy/dropout')):
        x = record[cls, regime]
        assert sum(bool(s[f]) for s in x['samples']) == x['n_verified']
        for s in x['samples']:
            assert (s[d] is None) == (not s[f])
            ms = round(1000*s[d]) if s[f] else 0
            assert 0 <= ms <= 60000
            table.append((ms, s[r], int(not s[f])))
        offsets.append(len(table))
    assert len(table) == 3240 and sum(x[2] for x in table) == 8
    return ck, beta, i32(table), i32(offsets)


@contextmanager
def native():
    with TemporaryDirectory(dir=HERE, prefix='native_') as name:
        tmp = Path(name)
        for path in (SOURCE, WORKSHOP):
            shutil.copyfile(path, tmp / path.name)
        env = {**os.environ, 'TEMP': '.', 'TMP': '.', 'TMPDIR': '.'}
        dll = tmp / 'p07.dll'
        # Explicit relative intermediate names avoid MinGW's ANSI temporary-name handling.
        subprocess.run(['g++', '-std=c++17', '-O3', '-fno-fast-math', '-c', SOURCE.name, '-o', 'p07.o',
                        '-save-temps=obj'], cwd=tmp, env=env, check=True)
        subprocess.run(['g++', '-shared', '-static', '-static-libgcc', '-static-libstdc++',
                        'p07.o', '-o', dll.name], cwd=tmp, env=env, check=True)
        lib = CDLL(str(dll))
        ip, dp, lp = (np.ctypeslib.ndpointer(dtype=t, flags='C_CONTIGUOUS') for t in
                      (np.int32, np.float64, np.int64))
        lib.init_model.argtypes = [c_int]*3 + [ip]*3
        lib.init_corridors.argtypes = [c_int, ip]
        lib.p07_run.argtypes = [c_int]*6 + [ip]*7 + [dp]*3 + [c_double]*4 + [lp, dp, ip]
        lib.set_dock_pivots.argtypes = []
        for symbol in ('init_model', 'init_corridors', 'set_dock_pivots', 'release_model', 'p07_run'):
            getattr(lib, symbol).restype = None
        try:
            yield lib
        finally:
            import _ctypes
            lib.release_model()
            _ctypes.FreeLibrary(lib._handle)


@dataclass(frozen=True)
class Day:
    seed: int
    demand: int
    wagons: np.ndarray
    background: np.ndarray
    closures: np.ndarray
    shift: np.ndarray
    notice: np.ndarray
    order: tuple
    stress: str
    sha256: str


def tape(top, ids, seed, demand):
    rng = Random(f'P07 calendar {seed}')
    boundary = [0, *(j*21600+rng.randrange(-900, 901, 30) for j in range(1, 4)), DAY]
    order = list(SHIFTS)
    rng.shuffle(order)
    stress = 'bay' if rng.randrange(2) == 0 else 'dock'
    work = make_workload(seed*1000+demand, waves=1, wagons_per_wave=demand, release_jitter_s=0)
    noise = Random(f'P07 workload {seed} {demand}')
    closures = [(ids[x.resource], x.start_s, x.end_s) for x in sample_closures(top, seed, DAY)]
    corridor = sorted(ids[k] for k in top.blockages.resources if 'aisle_0_' in k)
    wagon_releases, bg, shift, planned = [], [], [], []
    for idx, (start, end, kind) in enumerate(zip(boundary[:-1], boundary[1:], order, strict=True)):
        begin = start + rng.randrange(900, 2701, 30)
        stop = end - rng.randrange(600, 2101, 30)
        busy = kind == 'bay_or_dock'
        poor_port = rng.randrange(2)
        shift.append((start, end, int(kind == 'heavy'), begin if busy and stress=='dock' else DAY+1,
                      stop if busy and stress=='dock' else DAY+1, int(kind == 'traffic'), poor_port,
                      begin if busy and stress=='bay' else DAY+1, stop if busy and stress=='bay' else DAY+1, idx))
        q = demand//4 + (idx < demand%4)
        # Two partially overlapping release waves in each shift. Late cohorts get 3 h follow-up.
        for j in range(q):
            block = (j >= (q+1)//2)
            wagon_releases.append(min(end-1, start+int(block)*9900+noise.randrange(0, 6300)))
        for minutes in range(start, end, 300):
            spike = kind=='heavy' and begin<=minutes<stop
            active = kind=='traffic' and begin<=minutes<stop
            n_bg = 2 if spike else 1 if active or noise.random()<.40 else 0
            weights = (86, 5, 4, 5) if spike else (16, 22, 22, 40)
            for _ in range(n_bg):
                bg.append((min(end-1, minutes+noise.randrange(300)), noise.choices(range(4), weights)[0],
                           noise.randrange(2), noise.randrange(2)))
        if kind=='traffic':
            for a in range(begin, stop, 780):
                k = rng.choice(corridor)
                closures.append((k, a, min(stop, a+rng.randrange(180, 361, 30))))
        # Imperfect published work orders with lag and independent channel errors.
        level = [0.24, 0.15, 0.18, 0.12]
        if kind=='bay_or_dock':
            level[0 if stress=='bay' else 3] = .88
        elif kind=='heavy':
            level[2] = .88
        elif kind=='traffic':
            level[1] = .88
        for channel in range(4):
            nominal = level[channel]
            if rng.random() < .15:
                nominal = .8 if nominal < .5 else .25
            planned.append((channel, begin+rng.randrange(-2700, 2701, 30),
                            stop+rng.randrange(-1800, 1801, 30), nominal))
    notice = np.empty((DAY//EPOCH, 8))
    for k in range(DAY//EPOCH):
        for h, ahead in enumerate((1800, 3600)):
            target = k*EPOCH+ahead
            for ch in range(4):
                level = max((x[3] for x in planned if x[0]==ch and x[1]<=target<x[2]), default=.12)
                notice[k, h*4+ch] = min(1., max(0., level+noise.uniform(-.2, .2)))
    rows = [(t, *((2*x+1)//3 for x in (w.disassembly_s, *w.service_s, w.assembly_s)))
            for t, w in zip(sorted(wagon_releases), work.wagons, strict=True)]
    arrays = (i32(rows), i32(sorted(bg)), i32(sorted(closures)), i32(shift), notice)
    fingerprint_day = digest(b''.join(x.tobytes() for x in arrays))
    return Day(seed, demand, *arrays, tuple(order), stress, fingerprint_day)


class Experiment:
    def __init__(self, lib):
        self.lib = lib
        self.ck, self.beta, self.samples, self.offsets = load_inputs()
        self.top, self.ids, contracts, self.route_sha = model(lib, GUARD)
        corridors = i32(sorted({self.ids[a.resource] for a in self.top.arcs
                               if a.source.startswith('aisle_') and a.target.startswith('aisle_')}))
        lib.init_corridors(len(corridors), corridors)
        self.contract_checks = check_contracts(contracts, GUARD)
        lib.set_dock_pivots()
        self.classifier = np.zeros((3, 5, 17))

    def tapes(self, seeds, demand):
        return [tape(self.top, self.ids, seed, demand) for seed in seeds]

    def run(self, day, arm, config=MAIN):
        m = np.empty(len(METRICS), dtype=np.int64)
        trace = np.empty((DAY//EPOCH, 17)) if arm == 5 else np.empty(0)
        turnaround = np.empty(day.demand, dtype=np.int32)
        ck = self.ck
        self.lib.p07_run(day.demand, len(day.background), len(day.closures), config[3], arm, day.seed,
                         day.wagons, day.background, day.closures, day.shift, i32(config[:3]), self.samples,
                         self.offsets, day.notice, self.beta, self.classifier, ck['lambda_bg'],
                         ck['value_gain'], ck['shape'], ck['meso_gain'], m, trace, turnaround)
        row = dict(zip(METRICS, map(int, m), strict=True))
        assert all(row[name] == 0 for name in ZERO), (day.seed, config, arm, row)
        assert 0 <= row['completed'] <= day.demand and 0 <= row['on_time'] <= day.demand
        assert row['kit_n'] > 0 and row['on_time'] == int(np.count_nonzero(turnaround <= 10800))
        row['turnaround_s'] = turnaround.tolist()
        return (row, trace) if arm == 5 else row


def data(days, traces, h):
    steps = h*2
    features, targets = [], []
    for day, trace in zip(days, traces, strict=True):
        x = trace[:len(trace)-steps, :12]
        pub = day.notice[:len(x), 4*(h-1):4*h] if h else np.zeros((len(x), 4))
        features.append(np.column_stack((x, pub)))
        targets.append(trace[steps:, -1].astype(int))
    return features, targets


def fit(days, traces):
    export = []
    for h in range(3):
        xx, yy = data(days, traces, h)
        x, y = np.concatenate(xx), np.concatenate(yy)
        mu, sd = x.mean(0), x.std(0)
        sd[sd == 0] = 1
        a = np.column_stack((np.ones(len(x)), (x-mu)/sd))
        n = np.bincount(y, minlength=5)
        sample = (len(y)/np.maximum(n, 1)/5)**.85
        sample = sample[y]/sample[y].sum()
        target = np.eye(5)[y]

        def objective(flat):
            weight = flat.reshape(5, 17)
            score = a @ weight.T
            log_p = score-logsumexp(score, axis=1, keepdims=True)
            value = -np.sum(sample[:, None]*target*log_p)+.02*np.sum(weight[:, 1:]**2)/2
            grad = ((np.exp(log_p)-target)*sample[:, None]).T @ a
            grad[:, 1:] += .02*weight[:, 1:]
            return value, grad.ravel()

        solved = minimize(objective, np.zeros(85), method='L-BFGS-B', jac=True,
                          options={'ftol': 1e-12, 'gtol': 1e-8, 'maxiter': 500})
        assert solved.success, solved.message
        b = solved.x.reshape(5, 17)
        b[:, 1:] /= sd
        b[:, 0] -= b[:, 1:] @ mu
        export.append(np.round(b, 12))
    return np.asarray(export)


def classification(days, traces, weights):
    matrices, sequences = {}, []
    for h, minutes in enumerate(WORST):
        x, ys = data(days, traces, h)
        ps = [np.argmax(w @ weights[h, :, 1:].T + weights[h, :, 0], axis=1) for w in x]
        total = np.zeros((5, 5), dtype=int)
        for y, p in zip(ys, ps, strict=True):
            np.add.at(total, (y, p), 1)
        persist = np.zeros((5, 5), dtype=int)
        for y, t in zip(ys, traces, strict=True):
            np.add.at(persist, (y, t[:len(y), -1].astype(int)), 1)
        denom = persist.sum(0)+persist.sum(1)
        persist_f1 = np.divide(2*np.diag(persist), denom, out=np.zeros(5), where=denom!=0)
        diag, supports, calls = np.diag(total), total.sum(1), total.sum(0)
        recall = np.divide(diag, supports, out=np.zeros(5), where=supports!=0)
        f1 = np.divide(2*diag, supports+calls, out=np.zeros(5), where=supports+calls!=0)
        neg = total.sum()-supports
        false = np.divide(calls-diag, neg, out=np.zeros(5), where=neg!=0)
        leads, events = [[] for _ in LABELS], np.zeros(5, dtype=int)
        if h:
            for trace, pred in zip(traces, ps, strict=True):
                truth = trace[:, -1].astype(int)
                for i in range(1, len(truth)-1):
                    k = truth[i]
                    if k==4 or truth[i-1]==k or truth[i+1]!=k:
                        continue
                    events[k] += 1
                    possible = [t for t in range(max(0, i-2*h), i)
                                if t<len(pred) and pred[t]==k and truth[t]!=k and t+2*h<=i+1]
                    if possible:
                        leads[k].append((i-possible[0])*15)
        merged = [x for per_class in leads for x in per_class]
        matrices[str(minutes)] = {
            'confusion': total.tolist(), 'macro_f1': float(f1[:4].mean()), 'recall': recall.tolist(),
            'oracle_persistence_macro_f1': float(persist_f1[:4].mean()) if h else None,
            'f1': f1.tolist(), 'false_alarm_rate': false.tolist(), 'support': supports.tolist(),
            'unbound_alarm_rate': float(total[4, :4].sum()/max(1, supports[4])),
            'mean_lead_min': float(np.mean(merged)) if merged else None,
            'lead_by_class_min': [float(np.mean(a)) if a else None for a in leads],
            'anticipated': [len(a) for a in leads], 'onset_events': events.tolist(),
        }
        sequences.append([p.tolist() for p in ps])
    return matrices, sequences


def summarize(rows, demand):
    durations = np.concatenate([r['turnaround_s'] for r in rows])
    pooled_index = (95*len(durations)+99)//100-1
    return {
        'wagons': float(np.mean([r['completed'] for r in rows])),
        'compliance_pp': float(np.mean([100*r['on_time']/demand for r in rows])),
        'p95_h': float(np.mean([r['p95_s']/3600 for r in rows])),
        'pooled_p95_h': int(np.partition(durations, pooled_index)[pooled_index])/3600,
        'kit_min': float(np.mean([r['kit_s']/r['kit_n']/60 for r in rows])),
        'background': float(np.mean([r['background'] for r in rows])),
        'heavy_background': float(np.mean([r['heavy_background'] for r in rows])),
        'wip': float(np.mean([r['wip_s']/DAY for r in rows])),
        'overrun_pp': sum(r['overruns'] for r in rows)*100/max(1, sum(r['handoff_attempts'] for r in rows)),
        'slo_days': sum(100*r['on_time']>=95*demand and r['p95_s']<=10800 for r in rows),
        'audits': {k: sum(r[k] for r in rows) for k in ZERO},
    }


def signed_rank(delta):
    delta = np.round(delta, 12)
    delta = delta[delta != 0]
    rank = (2*rankdata(abs(delta))).astype(int)
    observed = int(rank[delta>0].sum())
    total = int(rank.sum())
    counts = Counter({0: 1})
    for r in rank:
        counts.update({t+int(r): n for t, n in counts.items()})
    p = sum(n for t, n in counts.items() if abs(2*t-total)>=abs(2*observed-total))/(1<<len(rank))
    return p, len(rank)


def tests(rows):
    endpoints = {
        'compliance_pp': (lambda r: 100*r['on_time']/80, 1),
        'wagons': (lambda r: r['completed'], 1),
        'kit_min': (lambda r: r['kit_s']/r['kit_n']/60, -1),
        'p95_h': (lambda r: r['p95_s']/3600, -1),
    }
    family = ((0, ('compliance_pp', 'wagons')), (1, ('compliance_pp',)),
              (2, ('kit_min', 'p95_h')), (3, ('compliance_pp',)))
    rng = np.random.default_rng(2707)
    pairs = rng.integers(0, len(BLIND), size=(10000, len(BLIND)))
    out = {}
    for i, (arm, keys) in enumerate(family, 1):
        results = {}
        for key in keys:
            metric, sign = endpoints[key]
            delta = np.array([metric(a)-metric(b) for a, b in zip(rows[4], rows[arm], strict=True)])
            p, n = signed_rank(delta)
            mean = float(delta.mean())
            results[key] = {'mean': mean, 'ci95': np.quantile(delta[pairs].mean(1), [.025, .975]).tolist(),
                            'p_exact': p, 'nonzero': n, 'favorable': mean*sign>0}
        out[f'H{i}'] = {'comparator': ARMS[arm], 'endpoints': results,
                        'p_joint': max(r['p_exact'] for r in results.values())}
    adjusted = 0.
    for i, row in enumerate(sorted(out.values(), key=lambda x: x['p_joint'])):
        adjusted = max(adjusted, min(1., (4-i)*row['p_joint']))
        row['p_holm'] = adjusted
        row['supported'] = adjusted<=.05 and all(r['favorable'] for r in row['endpoints'].values())
    return out


def capex(points):
    panels = []
    for weights in COSTS:
        for demand in TIERS:
            group = [p for p in points if p['demand']==demand]

            def cost(p):
                return round(sum(x*y for x, y in zip(weights, p['config'], strict=True)), 6)

            def feasible(p, target):
                return (p['wagons']>=target and p['compliance_pp']>=95 and p['pooled_p95_h']<=3
                        and sum(p['audits'].values())==0)

            def select(items):
                best = min(items, key=lambda p: (cost(p), -p['wagons'], -p['compliance_pp'], p['pooled_p95_h'],
                                                  tuple(p['config']), p['policy']), default=None)
                return None if best is None else {'point': best['id'], 'relative_cost': cost(best)}

            def dominates(a, b):
                x = (cost(a), -a['wagons'], -a['compliance_pp'], a['pooled_p95_h'])
                y = (cost(b), -b['wagons'], -b['compliance_pp'], b['pooled_p95_h'])
                return x!=y and all(u<=v for u, v in zip(x, y, strict=True))

            frontier = {}
            for name in (None, *(ARMS[a] for a in CAPEX_ARMS)):
                items = [p for p in group if name is None or p['policy']==name]
                frontier[name or 'all'] = [p['id'] for p in items if not any(dominates(q,p) for q in items)]
            solutions = {}
            for target in (50, 72):
                candidates = [p for p in group if feasible(p,target)]
                by_policy = {ARMS[a]: select([q for q in candidates if q['policy']==ARMS[a]]) for a in CAPEX_ARMS}
                adaptive = by_policy[ARMS[4]]
                savings = {name: (round(z['relative_cost']-adaptive['relative_cost'], 6)
                                  if z is not None and adaptive is not None else None)
                           for name, z in by_policy.items() if name!=ARMS[4]}
                solutions[str(target)] = {'optimum': select(candidates), 'by_policy': by_policy,
                                          'static_minus_bapc_cost': savings}
            panels.append({'costs': weights, 'demand': demand, 'frontier': frontier, 'solutions': solutions})
    return panels


def configure(seedset, pool, exp):
    days = exp.tapes(seedset, 80)
    raw = list(pool.map(lambda day: exp.run(day, 5), days))
    return days, [x[0] for x in raw], [x[1] for x in raw]


def develop(pool, exp, quick):
    days, _, traces = configure(DEV, pool, exp)
    exp.classifier = fit(days, traces)
    cl, _ = classification(days, traces, exp.classifier)
    print('DEV support and macro-F1', [(k, v['support'], round(v['macro_f1'], 3)) for k,v in cl.items()], flush=True)
    print('DEV label rate by stress', Counter((day.stress, int(k)) for day,t in zip(days,traces) for k in t[:,-1]), flush=True)
    for arm in range(5):
        rows = list(pool.map(lambda day: exp.run(day, arm), days))
        print(ARMS[arm], summarize(rows, 80), flush=True)
    designs = list(product(TIERS, (GRID if not quick else (GRID[0], GRID[1], GRID[-1])), CAPEX_ARMS))
    days_by_demand = {tier: exp.tapes(DEV[:(2 if quick else 6)], tier) for tier in TIERS}
    tasks = [(d, a, c) for tier, c, a in designs for d in days_by_demand[tier]]
    start = perf_counter()
    rows = list(pool.map(lambda x: exp.run(*x), tasks))
    print('DEV CAPEX kernel', len(rows), 'episodes in', round(perf_counter()-start, 3), 's', flush=True)
    n = len(days_by_demand[60])
    for i, (tier,c,a) in enumerate(designs):
        r = summarize(rows[i*n:(i+1)*n], tier)
        if quick or r['compliance_pp']>=92:
            print(tier,c,ARMS[a], [round(r[k],3) for k in ('wagons','compliance_pp','p95_h')], flush=True)


def evaluate(pool, exp):
    dev, dev_m, dev_t = configure(DEV, pool, exp)
    exp.classifier = fit(dev, dev_t)
    dev_stats, _ = classification(dev, dev_t, exp.classifier)
    days, d1_m, trace = configure(BLIND, pool, exp)
    cls, prediction = classification(days, trace, exp.classifier)
    main = [list(pool.map(lambda day: exp.run(day, arm), days)) for arm in range(5)]
    ablate = list(pool.map(lambda day: exp.run(day, 6), days))
    diagnostics = {}
    for name, comparison in (('BAPC_minus_no_pacing', ablate), ('BAPC_minus_reactive', main[3])):
        keys = ('wagons', 'compliance_pp', 'p95_h', 'kit_min', 'background', 'wip')
        aa, bb = summarize(main[4], 80), summarize(comparison, 80)
        diagnostics[name] = {k: aa[k]-bb[k] for k in keys}
    designs = list(product(TIERS, GRID, CAPEX_ARMS))
    days_by_tier = {tier: days if tier==80 else exp.tapes(BLIND, tier) for tier in TIERS}
    tasks = [(d, a, c) for tier, c, a in designs for d in days_by_tier[tier]]
    raw = list(pool.map(lambda x: exp.run(*x), tasks))
    points, n = [], len(BLIND)
    for i, (tier, c, a) in enumerate(designs):
        sample = raw[i*n:(i+1)*n]
        rows = [[r[k] for k in ('completed','on_time','p95_s','unfinished')] for r in sample]
        points.append({'id': i, 'demand': tier, 'config': c, 'policy': ARMS[a], 'seed_rows': rows,
                       'pooled_turnaround_histogram_s': sorted(Counter(t for r in sample for t in r['turnaround_s']).items()),
                       **summarize(sample, tier)})
    audits = {k: sum(r[k] for r in (dev_m+d1_m+sum(main, [])+ablate+raw)) for k in ZERO}
    assert not any(audits.values())
    return {
        'schema': 'rf_mars.p07.v9', 'protocol_sha256': fingerprint(PROTOCOL), 'sources_sha256': source_hashes(),
        'route_sha256': exp.route_sha, 'contract_checks': exp.contract_checks,
        'seeds': {'dev': DEV, 'blind': BLIND}, 'label_order': LABELS, 'feature_order': FEATURES,
        'dev': {'classifier': exp.classifier.tolist(), 'classification': dev_stats,
                'tapes': [d.sha256 for d in dev]},
        'policy_configuration': MAIN, 'policy_summary': {p: summarize(r, 80) for p, r in zip(ARMS,main,strict=True)},
        'paired': tests(main), 'policy_seed_rows': {p: r for p,r in zip(ARMS,main,strict=True)},
        'pacing_ablation_seed_rows': ablate, 'diagnostics': diagnostics,
        'classification': cls,
        'classification_days': [{'seed': d.seed, 'shift_order': d.order, 'windows': d.shift.tolist(),
                                 'stress': d.stress, 'features_and_relief': t.tolist(),
                                 'prediction': [p[i] for p in prediction]} for i,(d,t) in enumerate(zip(days,trace))],
        'capex_grid': GRID, 'capex_points': points, 'capex': capex(points),
        'capex_seed_row_order': ['completed','on_time','p95_s','unfinished_after_followup'],
        'tape_sha256_by_demand': {str(k): [d.sha256 for d in v] for k,v in days_by_tier.items()},
        'audit_violations': audits, 'episodes_per_pass': len(tasks)+len(DEV)+(2+len(ARMS))*len(BLIND),
        'same_state_branch_runs_per_pass': (len(DEV)+len(BLIND))*(DAY//EPOCH)*5,
    }


def render_figure(result, path):
    import matplotlib
    matplotlib.use('Agg')
    matplotlib.rcParams.update({'svg.hashsalt': 'p07-v9', 'svg.fonttype': 'none', 'font.family': 'DejaVu Sans',
                                'font.size': 9, 'axes.spines.top': False, 'axes.spines.right': False})
    from matplotlib import pyplot as plt
    from matplotlib.patches import Patch

    regimes = ('Bay', 'Traffic', 'Heavy fleet', 'Docking', 'Unbound / tied')
    colors = ('#ad3b61', '#3570aa', '#ac6912', '#368575', '#dfE4ea')
    palette = ('#677181', '#356f9d', '#a96931', '#80669c', '#178274')
    arm_short = ('Static 000', 'L3 only', 'All on', 'Reactive', 'P07-BAPC')
    fig = plt.figure(figsize=(12, 9.5), layout='constrained')
    gs = fig.add_gridspec(3, 1, height_ratios=(1.18, 1.15, 1.75))
    a = fig.add_subplot(gs[0])
    first = result['classification_days'][0]
    y = np.asarray(first['features_and_relief'])[:, -1].astype(int)
    p30, p60 = (np.asarray(first['prediction'][h]) for h in (1,2))
    for row,(values, ahead) in enumerate(((y,0), (p30,2), (p60,4))):
        for j,k in enumerate(values):
            a.broken_barh([((j+ahead)/4, .25)], (-row-.31, .62), facecolors=colors[k], linewidth=0)
    for i, ((beg,end,*_), label) in enumerate(zip(first['windows'], first['shift_order'], strict=True)):
        a.axvline(beg/3600, c='#a8b0bc', lw=.65, zorder=0)
        name = first['stress']+' stress' if label=='bay_or_dock' else label
        a.text((beg+end)/7200, .48, name.title(), ha='center', va='bottom', fontsize=8)
    for i in range(1,len(y)-1):
        k=y[i]
        if k==4 or y[i-1]==k or y[i+1]!=k:
            continue
        eligible=[j for j in range(max(0,i-4),i) if j<len(p60) and p60[j]==k and y[j]!=k and j+4<=i+1]
        if eligible:
            j=eligible[0]
            a.annotate('', xy=(i/4,-2.54), xytext=(j/4,-2.54),
                       arrowprops={'arrowstyle':'<->','color':colors[k],'lw':1.3})
            a.text((j+i)/8,-2.7,f'{(i-j)*15} min',ha='center',va='top',color=colors[k],fontsize=7)
    a.set(ylim=(-3.1,.87), xlim=(0,24), yticks=(0,-1,-2), yticklabels=('Counterfactual label','30 min, target time','60 min, target time'),
          xticks=np.arange(0,25,3), xlabel='Hours since first shift began')
    a.set_title(f'(a) Counterfactual bottlenecks and advance warnings, blind day {first["seed"]}', loc='left', fontweight='bold')
    a.legend(handles=[Patch(facecolor=c, label=n) for n,c in zip(regimes,colors)], ncols=5, loc='upper center',
             bbox_to_anchor=(.5,1.27), frameon=False)

    sub = gs[1].subgridspec(1,4)
    for i, (key,title) in enumerate((('wagons','Wagons per day'), ('compliance_pp','Within 3 h (%)'),
                                    ('kit_min','Kitting wait (min)'), ('p95_h','Daily P95 (h)'))):
        b=fig.add_subplot(sub[i])
        means=[result['policy_summary'][n][key] for n in ARMS]
        b.barh(range(5), means, color=palette, height=.62)
        b.set(yticks=range(5), yticklabels=arm_short if i==0 else ['']*5, xlim=(0,max(means)*1.23))
        b.invert_yaxis()
        b.grid(axis='x', linewidth=.45, alpha=.45)
        b.set_axisbelow(True)
        for j,value in enumerate(means):
            b.text(value+max(means)*.025,j,f'{value:.2f}',va='center',fontsize=8)
        b.set_xlabel(title)
        if i==0:
            b.set_title('(b) Policy transmission at 80 offered wagons/day', loc='left', fontweight='bold')

    sub = gs[2].subgridspec(2,3)
    points = {p['id']:p for p in result['capex_points']}
    for j,panel in enumerate(result['capex'][:3]):
        ax, ay = fig.add_subplot(sub[0,j]), fig.add_subplot(sub[1,j])
        for arm in CAPEX_ARMS:
            name=ARMS[arm]
            group=[points[k] for k in panel['frontier'][name]]
            cost=[sum(c*x for c,x in zip(panel['costs'], p['config'])) for p in group]
            for axis,metric in ((ax,'wagons'), (ay,'compliance_pp')):
                values = np.asarray([p[metric] for p in group])
                pairs = sorted({(round(c,6),v) for c,v in zip(cost,values)}, key=lambda z:(z[0],-z[1]))
                line = [(c,v) for k,(c,v) in enumerate(pairs) if k==0 or v>max(x[1] for x in pairs[:k])]
                axis.step(*zip(*line), where='post', color=palette[arm], lw=1.15, alpha=.85)
                axis.scatter(cost, values, color=palette[arm], label=arm_short[arm], s=13, alpha=.74)
        title = f'{panel["demand"]} offered wagons/day'
        if j==0:
            title = '(c) CAPEX frontier\n'+title
            ax.set_ylabel('Wagons per day')
            ay.set_ylabel('Within 3 h (%)')
        ax.set_title(title, loc='left', fontsize=9, fontweight='bold')
        ax.axhline(50, c='#8994a4', ls=':', lw=.75)
        ax.axhline(72, c='#8994a4', ls=':', lw=.75)
        ay.axhline(95, c='#8994a4', ls=':', lw=.75)
        ay.set_xlabel('Relative CAPEX')
        for axis in (ax,ay):
            axis.grid(axis='x', lw=.4, alpha=.45)
            axis.set_axisbelow(True)
        gaps=panel['solutions']['50']['static_minus_bapc_cost']
        marks = ['n/a' if x is None else f'{x:+.1f}' for x in gaps.values()]
        ay.text(.5,.02, '50/day cost gaps¹  '+ ' / '.join(marks),transform=ay.transAxes,ha='center',fontsize=7,
                bbox={'facecolor':'white','edgecolor':'none','alpha':.8})
        if j==2:
            ax.legend(loc='lower right', fontsize=7, frameon=False)
    fig.supxlabel('¹ Static 000 / L3 only / All on minus BAPC. Baseline weights (3, 1.8, 1, 8).', fontsize=8)
    fig.suptitle('RF-MARS bottleneck control and fleet sizing', fontsize=17, x=.02, ha='left', fontweight='bold')
    fig.savefig(path, format='svg', metadata={'Date': None, 'Creator': 'RF-MARS P07 v9'})
    plt.close(fig)


def report(result):
    s = result['policy_summary']
    p = result['paired']
    verify = result['verification']
    yes = lambda x: 'Supported' if x else 'Unsupported'
    lines = ['# Bottleneck-aware planning and control of robotic intralogistics systems', '',
             f"**{sum(x['supported'] for x in p.values())}/4 registered hypotheses supported.** "
             f"H4 against reactive switching was **{yes(p['H4']['supported']).lower()}**. "
             f"The study ran {result['episodes_per_pass']:,} whole-day episodes and "
             f"{result['same_state_branch_runs_per_pass']:,} counterfactual branches per pass. "
             'All seven audited violation counters were zero in whole-day runs.', '',
             '[Protocol](protocol.md) · [Lock](protocol.sha256) · [Result and seed rows](result.json) · [Vector figure](bottleneck_capex_pareto.svg)', '',
             '## D1 · Online classification and warning', '',
             'Labels identify the largest service-progress gain under a 20-minute same-state relief replay. '
             'A fifth outcome records near-zero or tied gains. Macro-F1 averages the four named classes. '
             'Entries give recall / false-alarm rate / support. False alarms are one-vs-rest. '
             'Lead time conditions on an anticipated onset that persisted at least two epochs. '
             'The persistence benchmark has access to the current counterfactual label.', '',
             '| Horizon | Macro-F1 | Oracle persistence F1 | Bay | Traffic | Heavy | Docking | Alarm when unbound | Mean warning (min) | Anticipated / onsets |',
             '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for h in ('0','30','60'):
        d=result['classification'][h]
        groups=[f'{a:.1%} / {b:.1%} / {n}' for a,b,n in zip(d['recall'][:4], d['false_alarm_rate'][:4], d['support'][:4])]
        ref='—' if d['oracle_persistence_macro_f1'] is None else f"{d['oracle_persistence_macro_f1']:.3f}"
        lead='—' if d['mean_lead_min'] is None else f"{d['mean_lead_min']:.2f}"
        hits='—' if h=='0' else f"{sum(d['anticipated'])} / {sum(d['onset_events'])}"
        lines.append(f"| {h} min | {d['macro_f1']:.3f} | {ref} | "+' | '.join(groups)+f" | {d['unbound_alarm_rate']:.1%} | {lead} | {hits} |")
    lines += ['', '| Horizon | Bay | Traffic | Heavy | Docking |', '|---|---:|---:|---:|---:|']
    for h in ('30','60'):
        d=result['classification'][h]
        cells=[f'{i}/{j}, '+('—' if k is None else f'{k:.1f} min') for i,j,k in zip(d['anticipated'][:4],d['onset_events'][:4],d['lead_by_class_min'][:4])]
        lines.append(f"| {h} min | "+' | '.join(cells)+' |')
    lines += ['', 'The classifier uses 12 causal telemetry features and four imperfect plan channels for forward targets. '
              'Each horizon uses a separately regularized set of linear class scores. Raw-scale coefficients, confusion '
              'matrices, resource-relief scores and predictions are in the result. Docking labels use a nominal-stratum '
              'replacement in replays, so the relief dose and sample support differ from those of fleet or bay relief.', '',
              '## D2 · Policy transmission and paired tests', '',
              'The comparison uses 80 releases/day, a (5 Heavy, 7 Medium, 7 Light) fleet and two bays per stage. '
              'Daily completions stop at 24 h. Every release has at least three hours of follow-up for compliance. '
              'Daily P95 includes unfinished exposure through 27 h and the reported value averages the 30 day-level quantiles. '
              'Kitting wait is first branch return to assembly start, among observed starts by day-end.', '',
              '| Policy | Wagons/day | ≤3 h (%) | Daily P95 (h) | Kitting (min) | Background/day | Heavy background/day | Mean WIP | Overruns (%) | Joint SLO days |',
              '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for name in ARMS:
        r=s[name]
        values=' | '.join(f'{r[k]:.2f}' for k in ('wagons','compliance_pp','p95_h','kit_min','background','heavy_background','wip','overrun_pp'))
        lines.append(f"| {name} | {values} | {r['slo_days']}/30 |")
    lines += ['', 'Contrasts are BAPC minus comparator. Intervals are marginal, paired day-cluster bootstrap intervals. '
              'A joint hypothesis uses the maximum exact endpoint p-value and requires the registered sign on every endpoint.', '',
              '| Hypothesis | Comparator | Endpoint | Mean [paired 95% CI] | Exact p | Holm p | Decision |',
              '|---|---|---|---:|---:|---:|---|']
    for name,r in sorted(p.items()):
        for label,e in r['endpoints'].items():
            lo,hi=e['ci95']
            lines.append(f"| {name} | {r['comparator']} | {label} | {e['mean']:+.3f} [{lo:+.3f}, {hi:+.3f}] | {e['p_exact']:.5g} | {r['p_holm']:.5g} | {yes(r['supported'])} |")
    lines += ['', '| Diagnostic contrast | Wagons/day | Compliance (pp) | Daily P95 (h) | Kitting (min) | Background/day | WIP |',
              '|---|---:|---:|---:|---:|---:|---:|']
    for name,r in result['diagnostics'].items():
        values=' | '.join(f'{r[k]:+.3f}' for k in ('wagons','compliance_pp','p95_h','kit_min','background','wip'))
        lines.append(f'| {name} | {values} |')
    lines += ['', 'The pacing ablation switches off the hold while retaining the classifier, temporal admission and other levers. '
              'This estimates the incremental pacing effect in the switched stack. The older +43.21 minute kitting contrast '
              'used a different workload and policy pair. '
              '[v8 premature queueing panel](../../../results/dual_track_v8/RF_MARS_3LAYER_TRANSMISSION_REPORT.md#4-station-attenuation-and-bottleneck-classification)', '',
              '## D3 · Joint fleet, bay and policy sizing', '',
              'Objective units are **parametric relative CAPEX weights**. Vendor and installation prices were outside the study. '
              'The exact minimizer is the least-cost feasible point among the frozen finite grid. The sample average of '
              'daily completions must meet the target, the pooled compliance must reach 95%, and the pooled nearest-rank P95 '
              'must stay within 3 h. All modeled violation counts must be zero. Pooled P95 and pooled compliance are equivalent '
              'threshold checks at 3 h given identical wagon denominators here. Day-level joint SLO counts in the result show variability. '
              'These are scenario-sample recommendations. The same held-out seeds estimate and select candidate designs.', '',
              'Each feasible policy cell shows relative cost and (Heavy, Medium, Light, bays per stage). '
              'Gaps are comparator minus BAPC in policy column order. Positive means BAPC is cheaper. A dash indicates an infeasible search or undefined gap.', '',
              '| Cost weights | Demand | Target | Static 000 | L3 only | All on | BAPC | Gaps vs BAPC | Joint optimum |',
              '|---|---:|---:|---|---|---|---|---|---|']
    pts={r['id']:r for r in result['capex_points']}
    for panel in result['capex']:
        for target,r in sorted(panel['solutions'].items()):
            cells=['—' if x is None else f"{x['relative_cost']:.1f} {tuple(pts[x['point']]['config'])}" for x in r['by_policy'].values()]
            gaps=['—' if x is None else f'{x:+.1f}' for x in r['static_minus_bapc_cost'].values()]
            best=r['optimum']
            tied=[] if best is None else [k for k,x in r['by_policy'].items() if x is not None and x['relative_cost']==best['relative_cost']]
            optimum='Infeasible' if best is None else f"{best['relative_cost']:.1f}, "+' / '.join(tied)
            lines.append(f"| {tuple(panel['costs'])} | {panel['demand']} | {target} | "+' | '.join(cells)+f" | {' / '.join(gaps)} | {optimum} |")
    lines += ['', 'The figure shows baseline relative weights. Points are policy-wise nondominated on cost, daily output, '
              'compliance and pooled P95. Steps show the best of each displayed outcome attained at or below a cost. '
              'The result stores all three weight panels, joint and per-policy Pareto membership, seed rows and pooled duration histograms.', '',
              '## Execution scope and reproduction', '',
              'F1/F2 evidence combines a graph-level Workshop-E replay with a continuous-simulation handoff distribution. '
              'The 72 s reservation envelope covers every realized audited interval, while a receipt overrun can incur a 12 s '
              'interlock hold before work resumes. The shared route adapter passed '
              f"{result['contract_checks']:,} schema checks per build. F3 certification requires vehicle, sensor, material-handling "
              'and site acceptance evidence.', '',
              f"Two C++17 builds produced identical untimed JSON and SVG in {verify['double_run_s']:.3f} s. "
              f"Untimed JSON SHA-256 `{verify['passes'][0]}`. SVG SHA-256 `{verify['svg_sha256']}`. "
              'Both native build directories were removed.', '',
              '[Runner](run_track_d_p07_v9.py) · [Docking raw handoff export](../l2_autonomous_docking/handoff_retry_cdf.json) · '
              '[Frozen L4 weights](../l4_congestion_transfer/ca_sg_ladp_dev_weights.json)', '']
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dev', action='store_true', help='Run development seeds only')
    parser.add_argument('--quick', action='store_true', help='Use a compact DEV CAPEX smoke')
    parser.add_argument('--freeze', action='store_true', help='Write the protocol and source lock, then exit')
    args = parser.parse_args()
    if args.freeze:
        assert not LOCK.exists(), 'Protocol already frozen'
        content = canonical({'protocol_sha256': fingerprint(PROTOCOL), 'sources_sha256': source_hashes()})
        with LOCK.open('xb') as f:
            f.write(content)
        print('Frozen protocol', fingerprint(PROTOCOL), flush=True)
        return
    if not args.dev:
        lock = json.loads(LOCK.read_bytes())
        assert lock['protocol_sha256'] == fingerprint(PROTOCOL) and lock['sources_sha256'] == source_hashes()
    start = perf_counter()
    with ThreadPoolExecutor(max_workers=min(24, os.cpu_count() or 1)) as pool:
        if args.dev:
            with native() as lib:
                develop(pool, Experiment(lib), args.quick)
            print('DEV seconds', round(perf_counter()-start, 3), flush=True)
            return
        passes, vectors = [], []
        with TemporaryDirectory(dir=HERE, prefix='figure_') as name:
            os.environ['MPLCONFIGDIR'] = name
            for i in (1, 2):
                tick = perf_counter()
                with native() as lib:
                    payload = evaluate(pool, Experiment(lib))
                passes.append(canonical(payload))
                svg = Path(name) / 'pareto.svg'
                render_figure(payload, svg)
                vectors.append(svg.read_bytes())
                print(f'Pass {i} {digest(passes[-1])} ({perf_counter()-tick:.2f} s)', flush=True)
    assert passes[0] == passes[1] and vectors[0] == vectors[1], 'Untimed JSON or SVG diverged'
    elapsed = perf_counter()-start
    assert elapsed <= 75., f'{elapsed:.2f} s exceeded double-run budget'
    assert not list(HERE.glob('native_*')) and not list(HERE.glob('figure_*')), 'Temporary build remains'
    payload['verification'] = {'matched': True, 'passes': [digest(x) for x in passes], 'svg_sha256': digest(vectors[0]),
                               'double_run_s': round(elapsed, 3), 'temporary_builds_remaining': 0}
    (HERE / 'result.json').write_bytes(canonical(payload))
    (HERE / 'bottleneck_capex_pareto.svg').write_bytes(vectors[0])
    (HERE / 'report.md').write_text(report(payload), encoding='utf-8', newline='\n')
    print(f'Double run verified in {elapsed:.2f} s; SVG {digest(vectors[0])}', flush=True)


if __name__ == '__main__':
    main()
