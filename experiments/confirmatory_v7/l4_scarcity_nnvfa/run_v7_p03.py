"""P03 confirmatory experiment. Run from any directory with python -B."""
import os
import sys
from concurrent.futures import ProcessPoolExecutor
import ctypes
import subprocess
from functools import lru_cache
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from time import perf_counter, perf_counter_ns

for key in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ[key] = '1'
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent.parent / 'decoupled_v6' / 'l4_hetero_dispatch'
sys.path.insert(0, str(PREVIOUS))

import numpy as np
import scipy
from scipy.special import softmax
from scipy.stats import rankdata
from l4_core import (BACKENDS, MATRICES, REGIMES, Episode, TICK,
                     aggregate_action, fabric, generate, match, selected)
from policies import Adam, Learner, assess, choose, discounted, values
from p03_exact import check_exact_fixture, exact_panel
from p03_report import render

DEV = tuple(range(2001, 2021))
OOD = tuple(range(5001, 5031))
FITS = tuple(range(5))
CELLS = tuple(product(range(2), repeat=3))
METHOD = {(0, 1, 0): 'LVFA', (1, 1, 0): 'Unconstrained_NNVFA',
          (1, 1, 1): 'ScarcityConstrained_NNVFA'}
METHOD.update({cell: 'Factorial_' + ''.join(map(str, cell)) for cell in CELLS if cell not in METHOD})
TARGET = METHOD[1, 1, 1]
MAIN = (TARGET, 'Analytical_OR', 'LVFA', 'Unconstrained_NNVFA', 'DFL', 'Rollout', 'NNPFA', 'LPFA')
METRICS = ('kits', 'tardiness_s', 'on_time_pp', 'kitting_wait_s', 'wait_cohort', 'heavy_misallocation_pp',
           'penalized_heavy_starts_pp', 'background_completed', 'unfinished_kits', 'idle_heavy_during_backlog_ticks')
PRIMARY = tuple(product(('kits', 'tardiness_s'), ('Analytical_OR', 'LVFA')))
WORKERS = min(16, os.cpu_count() or 8)


class Dispatch(Episode):
    def __init__(self, inst, backend, seed):
        super().__init__(inst, fabric(backend, inst.n) if isinstance(backend, int) else backend)
        self.scenario_seed = seed
        self.heavy_starts = 0
        self.penalized_starts = 0
        self.heavy_ids = np.flatnonzero(inst.tasks[:, 1] == 0)
        # The generator gives every announced kit one mandatory Heavy branch.
        self.mandatory = inst.plugin.branches[:, 0]

    def event(self, z):
        tasks = self.i.tasks
        pending_or_in_flight = np.any((tasks[self.heavy_ids, 0] <= z.t) & (self.c[self.heavy_ids] > z.t))
        announced = np.any((self.i.plugin.release <= z.t) & (self.c[self.mandatory] > z.t))
        return ((self.i.kind[z.robots, None] == 0) & (tasks[z.pending, 1] != 0)
                & (pending_or_in_flight or announced))

    def commit(self, z, a, event=None):
        rows = np.flatnonzero(a >= 0)
        heavy = self.i.kind[z.robots[rows]] == 0
        if heavy.any():
            self.heavy_starts += int(heavy.sum())
            if event is None:
                event = self.event(z)
            self.penalized_starts += int(event[rows, a[rows]].sum())
        super().commit(z, a)

    def outcomes(self):
        i, cutoff = self.i, self.i.horizon
        returns, join, start, end = i.plugin.schedule(self.c)
        assert (i.plugin.due <= cutoff).all() and (i.tasks[:, 0] < cutoff).all()
        joined = start <= cutoff
        done = end <= cutoff
        return dict(kits=int(done.sum()), tardiness_s=TICK*np.maximum(np.minimum(end, cutoff)-i.plugin.due, 0).mean(),
                    on_time_pp=100*np.mean(end <= i.plugin.due),
                    kitting_wait_s=TICK*(start[joined]-returns[joined].min(axis=1)).mean() if joined.any() else None,
                    wait_cohort=int(joined.sum()), join_precedence_violations=int(np.sum((start < join) & joined)),
                    heavy_misallocation_pp=100*self.low_heavy_busy/self.heavy_busy if self.heavy_busy else None,
                    penalized_heavy_starts_pp=100*self.penalized_starts/self.heavy_starts if self.heavy_starts else None,
                    heavy_busy_ticks=self.heavy_busy, heavy_contention_ticks=self.low_heavy_busy,
                    heavy_starts=self.heavy_starts, penalized_starts=self.penalized_starts,
                    background_completed=int(np.sum((i.tasks[:, 5] < 0) & (self.c <= cutoff))),
                    unfinished_kits=int((~done).sum()), released_kits=len(end),
                    idle_heavy_during_backlog_ticks=self.idle_while_heavy_pending,
                    heavy_backlog_ticks=self.heavy_pending_ticks, illegal_dispatches=self.invalid,
                    decisions=len(self.latency_ms))


def post_features(z, prior, backend, event):
    ep, t = z.ep, z.t
    inst = ep.i
    x = inst.tasks[z.pending]
    nr, nc = z.duration.shape
    def broad(v):
        return np.broadcast_to(v, (nr, nc))
    edge = np.stack((broad(1.), z.duration/6, broad(x[:, 3]/7),
                     -broad((x[:, 1] == 0)/1.), -broad((x[:, 1] == 1)/1.), -broad((x[:, 1] == 2)/1.),
                     z.base/10, broad(min(5, nc/inst.n)), broad(inst.kind[z.robots, None] == 0),
                     broad(t/inst.horizon), broad(x[:, 5] >= 0), broad(z.age/15),
                     broad(np.clip(z.slack, -25, 25)/15)), axis=-1)
    idle = np.zeros((nr, edge.shape[-1]))
    idle[:, 2] = ep.loc[z.robots]/7
    idle[:, 7:10] = edge[:, 0, 7:10]
    if prior:
        kit_cols = np.flatnonzero(x[:, 5] >= 0)
        tail, imbalance, variance = np.zeros((3, nr, nc))
        if len(kit_cols):
            recipes = x[kit_cols, 5]
            b = x[kit_cols, 6]
            siblings = inst.plugin.branches[recipes]
            observed = inst.tasks[siblings, 0] <= t
            expected = ep.pred_c[siblings]-t
            complete = ep.c[siblings] <= t
            committed = np.isfinite(expected)
            # Never read a future release time or future class mark into the forecast.
            offsets = np.where(observed, 0, np.maximum(inst.plugin.release[recipes, None] + [3, 2, 2, 2]-t, 1))
            means = np.where(complete, ep.c[siblings]-t, np.where(committed, expected, offsets+4))
            scale = (0., .40, .25)[backend]
            travel = np.where(committed, np.maximum(means, 1), 4)*scale
            sd = np.where(complete, 0, np.hypot(travel, np.where(committed, 0, 2)))
            keep = np.arange(4) != b[:, None]
            sib_tail = np.max(np.where(keep, means + 1.645*sd, -np.inf), axis=1)
            sib_max = np.max(np.where(keep, means, -np.inf), axis=1)
            sib_min = np.min(np.where(keep, means, np.inf), axis=1)
            sib_var = np.sum(np.where(keep, sd**2, 0), axis=1)
            own = z.duration[:, kit_cols]
            wait = own + 3
            sd_own = scale*own
            sd_wait = np.hypot(sd_own, 2.)
            tail[:, kit_cols] = (np.maximum(sib_tail, wait+1.645*sd_wait)-np.maximum(sib_tail, own+1.645*sd_own))/4
            imbalance[:, kit_cols] = (np.maximum(sib_max, wait)-np.minimum(sib_min, wait)
                                      -np.maximum(sib_max, own)+np.minimum(sib_min, own))/4
            variance[:, kit_cols] = (np.sqrt((sib_var+sd_wait**2)/4)-np.sqrt((sib_var+sd_own**2)/4))/2
        edge = np.concatenate((edge, np.stack((z.scarcity/8, z.kit_value/3, event, tail, imbalance, variance), axis=-1)), axis=-1)
        idle = np.pad(idle, ((0, 0), (0, 6)))
    return np.clip(edge, -5, 5), np.clip(idle, -5, 5)


def dispatch_action(z, method, models, lam, backend, fit):
    if method == 'Analytical_OR':
        return match(z.base+z.scarcity-z.kit_value, z.feasible), None
    if method == 'Rollout':
        return choose(z, 'ModelBased_Scenario_Rollout', {}), None
    m = models[method][fit]
    prior = method in PRIOR_METHODS
    if method in PRIOR_METHODS or method in NO_PRIOR_METHODS:
        event = z.ep.event(z) if prior else None
        edge, idle = post_features(z, prior, backend, event)
        score = z.base - 7*(values(m, edge)-m(idle)[:, None]).clip(-1.6, 1.6)
        if prior:
            score = score+z.scarcity-z.kit_value+lam*event
    else:
        event = None
        edge, idle = z.features()
        score = z.base - 3*(values(m, edge)-m(idle)[:, None]).clip(-5, 5)
    return match(score, z.feasible), event


PRIOR_METHODS = {METHOD[c] for c in CELLS if c[2]}
NO_PRIOR_METHODS = set(METHOD.values())-PRIOR_METHODS


def dev_case(seed, rep):
    assert seed in DEV
    return generate(seed, (seed+rep)%2, True, (seed+rep)%3), (seed//2+rep)%2


def audit_initial(inst, backend, seed):
    ep = Dispatch(inst, backend, seed)
    t = int(inst.tasks[:, 0].min())
    z = ep.context(t)
    assert z is not None and len(z.robots) == inst.n and z.feasible.any(axis=0).all()
    return len(z.pending)


def dual_pass(lam):
    starts = penalized = 0
    for seed in DEV:
        inst, backend = dev_case(seed, 0)
        ep = Dispatch(inst, backend, seed)
        for t in range(inst.horizon):
            z = ep.context(t)
            if z is not None:
                event = ep.event(z)
                ep.commit(z, match(z.base+z.scarcity-z.kit_value+lam*event, z.feasible), event)
        starts += ep.heavy_starts
        penalized += ep.penalized_starts
    return starts, penalized


def train_dual():
    lam = 4.
    trace = []
    for _ in range(4):
        starts, penalized = dual_pass(lam)
        rate = penalized/starts
        updated = float(np.clip(lam+20*(rate-.08), 0, 24))
        trace.append(dict(lambda_in=lam, starts=starts, penalized=penalized, rate=rate, lambda_out=updated))
        lam = updated
    return lam, trace


def train_trace(job):
    seed, rep = job
    inst, backend = dev_case(seed, rep)
    ep = Dispatch(inst, backend, seed)
    first = audit_initial(inst, backend, seed)
    rng = np.random.default_rng([seed, rep, 7103])
    features = np.zeros((inst.horizon, inst.n, 19))
    rewards = np.zeros(inst.horizon)
    slates = []
    for t in range(inst.horizon):
        z = ep.context(t)
        # Fit at every tick. Busy rows and idle rows without a candidate are represented explicitly.
        features[t, :, 2] = ep.loc/7
        features[t, :, 7] = min(5, np.sum((inst.tasks[:, 0] <= t) & ~np.isfinite(ep.started))/inst.n)
        features[t, :, 8] = inst.kind == 0
        features[t, :, 9] = t/inst.horizon
        features[t, :, 1] = np.maximum(0, ep.pred_free-t)/6
        if z is not None:
            event = ep.event(z)
            use_prior = ((t+rep) % 2 == 0)
            base = z.base+z.scarcity-z.kit_value if use_prior else z.base
            a = match(base-rng.gumbel(0, 1.65, z.base.shape), z.feasible)
            edge, idle = post_features(z, True, backend, event)
            features[t, z.robots] = idle+selected(edge-idle[:, None, :], a)
            if (t+seed+rep) % 5 == 0:
                slate = z.candidates()
                if len(slate) > 1:
                    e, d = z.features()
                    x = np.array([aggregate_action(e, d, m) for m in slate])
                    offset = np.array([-selected(z.base, m).mean()/3 for m in slate])
                    c = assess(z, slate, hindsight=True)
                    regret = (c-c.min())/len(z.robots)
                    # Collect an actual action/return under the logged slate behavior.
                    p = softmax(offset)
                    actor_a = rng.choice(len(slate), p=p)
                    a = slate[actor_a]
                    features[t, z.robots] = idle+selected(edge-idle[:, None, :], a)
                    slates.append((t, x, offset, regret, actor_a, p[actor_a]))
            ep.commit(z, a, event)
        rewards[t] = ep.accounting(t)/6
    returns = discounted(rewards)
    return features, rewards, [(x, o, r, a, p, returns[t], t//12) for t, x, o, r, a, p in slates], first


def new_model(dim, neural, fit, channel):
    rng = np.random.default_rng([fit, channel, 7105])
    if neural:
        return Learner([rng.normal(0, .24, (dim, 16)), rng.normal(0, .02, 16), rng.normal(0, .12, 16), np.zeros(1)])
    return Learner([rng.normal(0, .06, dim), rng.normal(0, .02, 1)])


def fit_vfa(features, rewards, cell, fit):
    neural, td, prior = cell
    x = features if prior else features[..., :13].copy()
    rng = np.random.default_rng([fit, 7106])
    dim = x.shape[-1]
    n = x.shape[-2]
    xx = x.reshape(-1, n, dim)
    m = new_model(dim, neural, fit, 1)
    opt = Adam(m, .012 if neural else .016)
    follow = np.pad(rewards[:, 1:], ((0, 0), (0, 1)))
    diag = []
    for _ in range(4):
        target = follow.copy()
        if td:
            pred = values(m, x).mean(axis=-1)
            for t in range(x.shape[1]-2, -1, -1):
                target[:, t] += .91*(.3*pred[:, t+1] + .7*target[:, t+1])
        yy = target.reshape(-1)
        for _ in range(90):
            ix = rng.integers(len(xx), size=64)
            xb = xx[ix].reshape(-1, dim)
            pred = m(xb).reshape(len(ix), n).mean(axis=1)
            opt.step(m.grad(xb, np.repeat(2*(pred-yy[ix])/(len(ix)*n), n)))
        diag.append(float(np.mean((values(m, x).mean(axis=-1)-target)**2)))
    return m, diag


def fit_references(slates, fit):
    cols = max(len(s[0]) for s in slates)
    num = len(slates)
    x = np.zeros((num, cols, 18))
    offset = np.full((num, cols), -np.inf)
    regret = np.zeros((num, cols))
    action, p, ret, time = zip(*(z[3:] for z in slates))
    rows = np.arange(num)
    for j, (f, o, r, *_) in enumerate(slates):
        x[j, :len(f)], offset[j, :len(f)], regret[j, :len(f)] = f, o, r
    action, p, ret, time = map(np.asarray, (action, p, ret, time))
    adv = ret.copy()
    for t in np.unique(time):
        adv[time == t] -= ret[time == t].mean()
    result = {}
    for name in ('DFL', 'LPFA', 'NNPFA'):
        m = new_model(18, name == 'NNPFA', fit, 2 if name == 'DFL' else 3)
        opt = Adam(m, .022 if name == 'DFL' else .012)
        trace = []
        for it in range(91 if name == 'DFL' else 25):
            prob = softmax(values(m, x)+offset, axis=1)
            if name == 'DFL':
                expected = (prob*regret).sum(axis=1)
                g = prob*(regret-expected[:, None])
                trace.append(float(expected.mean()))
            else:
                ratio = prob[rows, action]/p
                weight = np.where(((adv > 0) & (ratio > 1.25)) | ((adv < 0) & (ratio < .8)), 0, ratio*adv)
                g = prob.copy()
                g[rows, action] -= 1
                g *= weight[:, None]
                trace.append(float(np.mean(ratio*adv)))
            if it < (90 if name == 'DFL' else 24):
                opt.step(m.grad(x.reshape(-1, 18), g.ravel()/num))
        result[name] = (m, [trace[0], trace[-1]])
    return result


def fit_job(job):
    fit, x, r, slates = job
    result = {METHOD[cell]: fit_vfa(x, r, cell, fit) for cell in CELLS}
    result.update(fit_references(slates, fit))
    return {k: (m.hashes_ready(), diag) for k, (m, diag) in result.items()}


def unpack(payload):
    models = {key: [Learner([np.asarray(p) for p in fit]) for fit in fits] for key, fits in payload.items()}
    for fits in models.values():
        for m in fits:
            for p in m.parameters:
                p.flags.writeable = False
    return models


def evaluate(inst, backend, seed, method, models, lam, fit):
    ep = Dispatch(inst, backend, seed)
    for t in range(inst.horizon):
        before = perf_counter_ns()
        if method == 'Rollout':
            ep.forecast_update(t)
        z = ep.context(t)
        if z is not None:
            a, event = dispatch_action(z, method, models, lam, backend, fit)
            ep.latency_ms.append((perf_counter_ns()-before)*1e-6)
            ep.commit(z, a, event)
        ep.accounting(t)
    return ep.outcomes(), float(np.percentile(ep.latency_ms, 95))


MODELS = None
DUAL = None


def init_pool(payload, lam):
    global MODELS, DUAL
    MODELS, DUAL = unpack(payload), lam


def ood_cell(job):
    seed, regime, matrix = job
    backend = (matrix+seed-OOD[0]) % 3
    inst = generate(seed, regime, True, matrix)
    first = audit_initial(inst, backend, seed)
    methods = MAIN if regime == 0 else tuple(dict.fromkeys((*MAIN, *METHOD.values())))
    episodes, timings = [], []
    for method in methods:
        for fit in (FITS if method in MODELS else (None,)):
            scores, ms = evaluate(inst, backend, seed, method, MODELS, DUAL, fit)
            episodes.append(dict(method=method, fit=fit, **scores))
            timings.append(ms)
    return dict(seed=seed, regime=regime, matrix=matrix, backend=backend, first_pending=first, episodes=episodes), timings


def small_job(ind):
    return exact_panel(ind, MODELS, DUAL, TARGET, Dispatch, dispatch_action)


def scale(models, lam):
    out = []
    for n, seed in product((10, 50, 100, 300), OOD[:10]):
        inst = generate(seed, 1, True, seed%3, n)
        rng = np.random.default_rng([seed, 9333])
        ep = Dispatch(inst, 2, seed)
        t = 31
        elig = np.flatnonzero(inst.tasks[:, 0] <= t)
        k = min(len(elig), round(1.5*n))
        skipped = np.setdiff1d(elig, rng.choice(elig, k, replace=False))
        ep.started[skipped] = inst.tasks[skipped, 0]
        ep.c[skipped] = t
        for method in rng.permutation(MAIN):
            fit = (seed-OOD[0])%len(FITS) if method in models else None
            times = []
            for rep in range(4):
                ep.forecast_error.fill(0.)
                before = perf_counter_ns()
                if method == 'Rollout':
                    ep.forecast_update(t)
                z = ep.context(t)
                a, _ = dispatch_action(z, method, models, lam, 2, fit)
                elapsed = (perf_counter_ns()-before)*1e-6
                r = np.flatnonzero(a >= 0)
                assert z.feasible[r, a[r]].all()
                if rep:
                    times.append(elapsed)
            out.append(dict(n=n, seed=seed, method=str(method), fit=fit, pending=k, ms=times))
    return out


def dump(obj, indent=None):
    def fallback(x):
        return x.item() if isinstance(x, np.generic) else x.tolist()
    return json.dumps(obj, default=fallback, ensure_ascii=False, sort_keys=True, allow_nan=False, indent=indent)


def digest(obj):
    return sha256(dump(obj).encode('utf-8')).hexdigest()


@lru_cache(maxsize=None)
def boot(n):
    return np.random.default_rng([7108, n]).integers(n, size=(10000, n))


BOOTSTRAP = None


def interval(d):
    data = np.ascontiguousarray(d, dtype=np.float64)
    idx = boot(len(data))
    means = np.empty(len(idx), dtype=np.float64)
    assert BOOTSTRAP is not None
    BOOTSTRAP.paired_means(data, idx, len(data), len(idx), means)
    return np.percentile(means, [2.5, 97.5])


def summarize_with_native(cases, latency):
    global BOOTSTRAP
    from tempfile import TemporaryDirectory
    with TemporaryDirectory(prefix='p03_native_', dir=HERE) as directory:
        library = Path(directory)/('paired.dll' if os.name == 'nt' else 'paired.so')
        env = dict(os.environ, TMP='.', TEMP='.', TMPDIR='.')
        subprocess.run(['g++', '-std=c++17', '-O3', '-pipe', '-c', '../bootstrap_v7.cpp', '-o', 'bootstrap.o'],
                       check=True, env=env, cwd=directory)
        subprocess.run(['g++', '-shared', '-static-libgcc', '-static-libstdc++', 'bootstrap.o', '-o', library.name],
                       check=True, env=env, cwd=directory)
        bin_lib = ctypes.CDLL(str(library))
        float_array = np.ctypeslib.ndpointer(dtype=np.float64, flags='C_CONTIGUOUS')
        index_array = np.ctypeslib.ndpointer(dtype=np.int64, flags='C_CONTIGUOUS')
        bin_lib.paired_means.argtypes = [float_array, index_array, ctypes.c_int, ctypes.c_int, float_array]
        bin_lib.paired_means.restype = None
        BOOTSTRAP = bin_lib
        try:
            probe = np.arange(30, dtype=float)
            expected = np.percentile(probe[boot(30)].mean(axis=1), [2.5, 97.5])
            assert np.allclose(interval(probe), expected, rtol=0, atol=1e-12)
            return summarize(cases, latency)
        finally:
            BOOTSTRAP = None
            if os.name == 'nt':
                import _ctypes
                _ctypes.FreeLibrary(bin_lib._handle)


def signed_rank(d):
    x = np.round(d, 10)
    x = x[x != 0]
    ranks = np.rint(2*rankdata(np.abs(x), method='average')).astype(int)
    observed = int(ranks[x > 0].sum())
    total = int(ranks.sum())
    counts = np.zeros(total+1, dtype=np.int64)
    counts[0] = 1
    for r in ranks:
        counts[r:] += counts[:-r].copy()
    tail = int(counts[np.abs(2*np.arange(total+1)-total) >= abs(2*observed-total)].sum())
    return tail/(1 << len(x)), len(x), tail, 1 << len(x)


def summarize(cases, timing):
    from collections import defaultdict
    cells = {}
    latency = defaultdict(list)
    for case, time in zip(cases, timing):
        records = defaultdict(list)
        for e, ms in zip(case['episodes'], time):
            records[e['method']].append(e)
            latency[(case['regime'], e['method'])].append(ms)
        cells[(case['seed'], case['regime'], case['matrix'])] = records

    def mean(rows, metric):
        v = [r[metric] for r in rows if r[metric] is not None]
        return float(np.mean(v)) if v else None

    def groups(method, metric, sid, regimes, fit=None):
        return [mean([r for r in cells[sid, reg, mat][method] if fit is None or r['fit'] == fit], metric)
                for reg, mat in product(regimes, range(3))]

    def paired(method, comparator, metric):
        diffs, counts = {}, {}
        for seed in OOD:
            a = groups(method, metric, seed, (1, 2))
            b = groups(comparator, metric, seed, (1, 2))
            d = [x-y for x, y in zip(a, b) if x is not None and y is not None]
            if d:
                diffs[seed] = float(np.mean(d))
                counts[seed] = len(d)
        d = np.array(list(diffs.values()))
        p, nz, tail, denom = signed_rank(d)
        return dict(method=method, comparator=comparator, metric=metric, n=len(d), nonzero=nz,
                    delta=d.mean(), ci=interval(d), exact_p=p, exact_numerator=tail,
                    exact_denominator=denom, seed_deltas=diffs, paired_cells=counts)

    primary = [paired(TARGET, name, metric) for metric, name in PRIMARY]
    adjusted = 0.
    for index, row in enumerate(sorted(primary, key=lambda r: r['exact_p'])):
        adjusted = max(adjusted, min(1., (4-index)*row['exact_p']))
        row['holm_p'] = adjusted
        row['superiority'] = adjusted <= .05 and (row['delta'] > 0 if row['metric'] == 'kits' else row['delta'] < 0)
    secondary = [paired(TARGET, name, metric) for name in MAIN if name != TARGET for metric in METRICS]
    panel = {}
    for key, regimes in [('confirmatory', (1, 2)), ('Surge', (1,)), ('Mix Shift', (2,)), ('Steady', (0,))]:
        panel[key] = {}
        for method in MAIN:
            data = {}
            for metric in METRICS:
                by_seed = [groups(method, metric, s, regimes) for s in OOD]
                d = [np.mean(v) for r in by_seed if (v := [x for x in r if x is not None])]
                entry = dict(mean=np.mean(d), ci=interval(d), n=len(d), included_cells=sum(x is not None for r in by_seed for x in r)) if d else None
                if entry and method in {TARGET, 'Unconstrained_NNVFA', 'LVFA', 'DFL', 'LPFA', 'NNPFA'}:
                    by_fit = []
                    for f in FITS:
                        vals = [groups(method, metric, s, regimes, f) for s in OOD]
                        fit_seed_means = [np.mean(v) for r in vals if (v := [x for x in r if x is not None])]
                        by_fit.append(dict(fit=f, mean=np.mean(fit_seed_means), ci=interval(fit_seed_means), n=len(fit_seed_means)))
                    means = [r['mean'] for r in by_fit]
                    entry.update(fits=by_fit, fit_min=min(means), fit_max=max(means), fit_sd=np.std(means, ddof=1))
                data[metric] = entry
            data['mean_episode_p95_latency_ms'] = np.mean([v for r in regimes for v in latency[r, method]])
            panel[key][method] = data
    design = {}
    effects = {}
    for metric in ('kits', 'tardiness_s', 'heavy_misallocation_pp', 'penalized_heavy_starts_pp'):
        # Align optional outcomes at the same seed, regime and compatibility in all eight cells.
        data = [np.asarray([groups(METHOD[c], metric, s, (1, 2)) for c in CELLS], float) for s in OOD]
        aligned = [x[:, np.isfinite(x).all(axis=0)] for x in data]
        x = np.asarray([y.mean(axis=1) for y in aligned if y.shape[1]])
        seeds = [s for s, y in zip(OOD, aligned) if y.shape[1]]
        design[metric] = {METHOD[c]: dict(mean=x[:, j].mean(), ci=interval(x[:, j])) for j, c in enumerate(CELLS)}
        sign = 2*np.asarray(CELLS)-1
        effects[metric] = {}
        for axes in ((0,), (1,), (2,), (0, 1), (0, 2), (1, 2), (0, 1, 2)):
            d = x@np.prod(sign[:, axes], axis=1)/4
            effects[metric][''.join('ABC'[j] for j in axes)] = dict(delta=d.mean(), ci=interval(d), n=len(d), seed_deltas=dict(zip(seeds, d)))
    return dict(primary=primary, secondary=secondary, panel=panel, factorial=dict(cells=design, effects=effects))


def main():
    start = perf_counter()
    protocol = sha256((HERE/'protocol.md').read_bytes()).hexdigest()
    assert protocol == PROTOCOL_SHA256, 'Protocol changed after registration'
    assert len(OOD) == 30 and len(DEV) == 20 and not set(DEV)&set(OOD)
    assert len(PRIMARY) == 4
    assert signed_rank(np.ones(30)) == (2/2**30, 30, 2, 2**30)
    assert signed_rank(np.array([0, 1, -1])) == (1., 2, 4, 4)
    fixture = check_exact_fixture()
    lam, dual_trace = train_dual()
    print(f'DEV dual frozen at {lam:.4f} after {perf_counter()-start:.1f} s', flush=True)
    with ProcessPoolExecutor(max_workers=WORKERS) as pool:
        trace = list(pool.map(train_trace, product(DEV, (0, 1))))
        x, r = (np.asarray([one[j] for one in trace]) for j in range(2))
        slates = [s for one in trace for s in one[2]]
        fitted = list(pool.map(fit_job, [(f, x, r, slates) for f in FITS]))
    payload = {method: [f[method][0] for f in fitted] for method in fitted[0]}
    diagnostic = {method: [f[method][1] for f in fitted] for method in fitted[0]}
    frozen = digest(dict(weights=payload, scarcity_dual=lam))
    models = unpack(payload)
    print(f'DEV complete at {perf_counter()-start:.1f} s. Frozen checkpoint {frozen}', flush=True)
    with ProcessPoolExecutor(max_workers=WORKERS, initializer=init_pool, initargs=(payload, lam)) as pool:
        exact = [pool.submit(small_job, ind) for ind in range(20)]
        scheduled = pool.map(ood_cell, product(OOD, range(3), range(3)), chunksize=1)
        cases, latency = zip(*scheduled)
        exact = [f.result() for f in exact]
    print(f'OOD and exact panels complete at {perf_counter()-start:.1f} s', flush=True)
    timing = scale(models, lam)
    stats = summarize_with_native(cases, latency)
    # Timing fields and process metadata are excluded. Decision outcomes, inference and certificates are included.
    panel_latency = {k: {m: row.pop('mean_episode_p95_latency_ms') for m, row in v.items()} for k, v in stats['panel'].items()}
    outcome = dict(protocol_sha256=protocol, seeds=dict(dev=DEV, ood=OOD, fit=FITS),
                   checkpoint=dict(sha256=frozen, weights=payload, diagnostics=diagnostic, dual=lam, dual_trace=dual_trace,
                                   dev_transitions=len(x)*x.shape[1], dev_slate_states=len(slates),
                                   dev_initial_pending=[one[3] for one in trace]),
                   workload=dict(regimes=REGIMES, matrices=MATRICES, backends=BACKENDS),
                   outcome_cells=cases, stats=stats, exact=exact, exact_fixture=fixture)
    sources = ('run_v7_p03.py', 'p03_exact.py', 'p03_report.py', 'bootstrap_v7.cpp')
    hashes = {name: sha256((HERE/name).read_bytes()).hexdigest() for name in sources}
    hashes.update({'v1.8/'+p.name: sha256(p.read_bytes()).hexdigest() for p in
                   (PREVIOUS/name for name in ('l4_core.py', 'policies.py', 'transport_interface.py', 'kitting.py'))})
    result = dict(untimed_sha256=digest(outcome), deterministic=outcome, source_sha256=hashes,
                  runtime=dict(seconds=perf_counter()-start, worker_processes=WORKERS, logical_cores=os.cpu_count(),
                               python=sys.version.split()[0], numpy=np.__version__, scipy=scipy.__version__),
                  timings=dict(scale=timing, mean_episode_p95_latency_ms=panel_latency,
                               episode_p95_latency_ms=[dict(seed=c['seed'], regime=c['regime'], matrix=c['matrix'], ms=ms)
                                                       for c, ms in zip(cases, latency)]))
    (HERE/'result.json').write_text(dump(result), encoding='utf-8')
    (HERE/'report.md').write_text(render(result, MAIN, METRICS, METHOD), encoding='utf-8')
    print(f"Episodes={sum(len(c['episodes']) for c in cases)} exact={len(exact)} seconds={perf_counter()-start:.2f}", flush=True)
    print(f"Untimed SHA-256 {result['untimed_sha256']}", flush=True)


PROTOCOL_SHA256 = 'ccc4b627f4e55ca4be6a899e47f4d267917070cfa781c9f2e1d46d2d3e6fd32a'

if __name__ == '__main__':
    main()
