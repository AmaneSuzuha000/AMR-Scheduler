"""P03 v8 runner and S4 frozen-policy interface. Run with Python -B, never -O."""
import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import ctypes
from functools import lru_cache
from hashlib import sha256
from itertools import permutations, product
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter, perf_counter_ns

for key in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ[key] = '1'
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
V7 = ROOT/'experiments'/'confirmatory_v7'/'l4_scarcity_nnvfa'
sys.path.insert(0, str(V7))

import numpy as np
import scipy
from scipy.stats import rankdata
from run_v7_p03 import (Dispatch, post_features, train_trace, fit_vfa, unpack,
                       dev_case, audit_initial, dual_pass)
from l4_core import (BACKENDS, MATRICES, REGIMES, TICK, fabric, generate, match)
from policies import choose, values
import p03_exact as exact

PROTOCOL_SHA256 = '764f830ab351f01523e54de787bb0e14c5c996d04990a103b01f8ff8906a62a1'
DEV = tuple(range(2001, 2021))
BLIND = tuple(range(6001, 6031))
EXACT = tuple(range(6101, 6121))
TIMING = tuple(range(6201, 6211))
FITS = tuple(range(5))
FULL, OR, NN, LV, ROLLING, ROLLOUT = ('SG_LADP_Full', 'Analytical_OR', 'ScarcityConstrained_NNVFA',
                                     'LVFA', 'RollingExact_OR', 'Rollout')
DUAL, HEAVY, JOIN, TD = ('Drop_ScarcityDual', 'Drop_HeavyOppCost', 'Drop_ForkJoinMarginals', 'Drop_LinearTD')
DROPS = (DUAL, HEAVY, JOIN, TD)
PRINCIPAL = (FULL, OR, NN, LV, ROLLING, ROLLOUT)
ARMS = (*PRINCIPAL, *DROPS)
LEARNED = (FULL, NN, LV, DUAL, HEAVY, JOIN)
FIVE = (*LEARNED, TD)
MASKS = {DUAL: (15,), HEAVY: (13,), JOIN: (14, 16, 17, 18)}
PRIMARY = (('H1', OR, 'kits', 1), ('H2', OR, 'tardiness_s', -1),
           ('H3', NN, 'kits', 1), ('H4', NN, 'tardiness_s', -1))
MECHANISM = ('kits', 'tardiness_s', 'heavy_misallocation_pp', 'idle_heavy_during_backlog_ticks',
             'penalized_heavy_starts_pp')
METRICS = (*MECHANISM, 'unfinished_kits', 'background_completed', 'wait_cohort', 'kitting_wait_s', 'on_time_pp')
SMALL_ARMS = (FULL, NN, OR, 'RollingExact', LV)
FEATURES = ('dispatched', 'duration/6', 'node/7', '-task_is_H', '-task_is_M', '-task_is_L', 'base/10',
            'min(5,pending/N)', 'robot_is_H', 't/horizon', 'task_is_kit', 'age/15', 'clip(slack,-25,25)/15',
            'heavy_opportunity_cost/8', 'join_credit/3', 'scarcity_event', 'join_tail_delta/4',
            'join_spread_delta/4', 'root_mean_variance_delta/2')
WORKERS = min(24, os.cpu_count() or 8)
CHECKPOINT = 'sg_ladp_dev_weights.json'
MANIFEST = 'registration.json'
AMENDMENT = 'registration_exact_correction.json'
MODELS = DUAL_VALUE = NATIVE = None
V7_OPTIMIZE = exact.optimize


def json_text(x, indent=None):
    def encode(a):
        if isinstance(a, np.generic):
            return a.item()
        if isinstance(a, np.ndarray):
            return a.tolist()
        raise TypeError(type(a))
    return json.dumps(x, sort_keys=True, separators=(',', ':') if indent is None else None,
                      ensure_ascii=False, allow_nan=False, default=encode, indent=indent)


def json_bytes(x, indent=None):
    return json_text(x, indent).encode('utf-8')


def digest(x):
    return sha256(x).hexdigest()


def save(name, payload):
    (HERE/name).write_bytes(payload)


def source_hashes():
    sources = [HERE/'run_p03_v8.py', HERE/'rolling_exact.cpp', V7/'run_v7_p03.py', V7/'p03_exact.py',
               V7/'bootstrap_v7.cpp', V7/'p03_report.py']
    base = ROOT/'experiments'/'decoupled_v6'/'l4_hetero_dispatch'
    sources.extend(base/f'{s}.py' for s in ('l4_core', 'policies', 'transport_interface', 'kitting'))
    return {p.relative_to(ROOT).as_posix(): digest(p.read_bytes()) for p in sources}


def precheck():
    if not __debug__:
        raise RuntimeError('Audit assertions must remain enabled')
    assert digest((HERE/'protocol.md').read_bytes()) == PROTOCOL_SHA256
    keys = (DEV, BLIND, EXACT, TIMING, tuple(range(3001, 3011)), tuple(range(5001, 5031)),
            tuple(83030000+s for s in EXACT), tuple(83040000+s for s in TIMING),
            tuple(73050000+s for s in range(5021, 5041)))
    assert sum(len(x) for x in keys) == len(set().union(*map(set, keys)))
    assert len(BLIND) == 30 and len(DEV) == len(EXACT) == 20
    assert len(PRIMARY) == 4 and len(FITS) == 5


def dev_trace(case):
    seed, _ = case
    assert seed in DEV
    # Reuse the exact v7 realized behavior (including the logged softmax decisions);
    # discard only unused actor/DFL labels, never condition a VFA on them.
    x, r, _, preflight = train_trace(case)
    return x, r, preflight


def fit_job(args):
    fit, x, r = args
    out, diag = {}, {}
    for method in LEARNED:
        if method in MASKS:
            feature = x.copy()
            feature[..., MASKS[method]] = 0
        else:
            feature = x
        m, loss = fit_vfa(feature, r, (method == NN, True, method != LV), fit)
        if method in MASKS:
            # The v7 L2 regularizer modifies coefficients even on masked inputs.
            # Zero these coefficients in the export as well as the corresponding inputs.
            m.parameters[0][list(MASKS[method])] = 0
        out[method], diag[method] = m.hashes_ready(), loss
    out[TD], diag[TD] = [[0.]*len(FEATURES), [0.]], []
    return out, diag


def train_checkpoint(pool):
    dual, trace = 4., []
    for _ in range(4):
        starts, penalized = dual_pass(dual)
        rate = penalized/starts if starts else None
        nxt = float(np.clip(dual+20*(rate-.08), 0, 24)) if starts else dual
        trace.append(dict(lambda_in=dual, starts=starts, penalized=penalized, rate=rate, lambda_out=nxt))
        dual = nxt
    traces = list(pool.map(dev_trace, product(DEV, (0, 1))))
    x, r, initial = zip(*traces)
    x, r = np.asarray(x), np.asarray(r)
    fitted = list(pool.map(fit_job, [(f, x, r) for f in FITS]))
    params = {m: [fit[0][m] for fit in fitted] for m in FIVE}
    diagnostics = {m: [fit[1][m] for fit in fitted] for m in FIVE}
    cp = dict(schema='p03_sg_ladp_dev_v1', protocol_sha256=PROTOCOL_SHA256, dev_seeds=DEV, fit_seeds=FITS,
              assembly_tick_s=TICK, interface=dict(feature_order=FEATURES, feature_clip=[-5, 5],
                value_scale=-7, linear_value_clip=None, backend_feature_scales=[0, .4, .25],
                default_integration_fit=0, default_integration_fit_rule='fixed first RNG index, not OOD-selected'),
              scarcity_dual=dual, dev_dual_trace=trace, models=params, fit_diagnostics=diagnostics,
              dev_trace_sha256=digest(x.tobytes()+r.tobytes()), dev_transitions=x.shape[0]*x.shape[1],
              dev_trace_preflights=initial)
    return json_bytes(cp, indent=2)


class FrozenSGLADP:
    """S4 interface: call .act(z, backend) on v1.8 Context with v7 Dispatch event support."""
    def __init__(self, checkpoint=HERE/CHECKPOINT, fit_seed=0):
        raw = Path(checkpoint).read_bytes()
        manifest = json.loads((HERE/MANIFEST).read_bytes())
        if digest(raw) != manifest['checkpoint_sha256']:
            raise ValueError('Unregistered checkpoint bytes')
        cp = json.loads(raw)
        if cp['schema'] != 'p03_sg_ladp_dev_v1' or cp['protocol_sha256'] != PROTOCOL_SHA256 or fit_seed not in FITS:
            raise ValueError('Invalid checkpoint schema, protocol, or fit seed')
        if tuple(cp['interface']['feature_order']) != FEATURES:
            raise ValueError('Unexpected feature order')
        self.fit_seed = fit_seed
        self.lambda_scarcity = cp['scarcity_dual']
        self.beta = np.asarray(cp['models'][FULL][fit_seed][0])
        self.beta.flags.writeable = False
        self.checkpoint_sha256 = digest(raw)

    def act(self, z, backend):
        """Backend codes: 0 deterministic, 1 stochastic, 2 congestion. Return column IDs or -1."""
        event = z.ep.event(z)
        return match(linear_score(z, FULL, self.beta, self.lambda_scarcity, backend, event), z.feasible)


def linear_score(z, method, beta, lam, backend, event):
    edge, idle = post_features(z, True, backend, event)
    if method in MASKS:
        edge[..., MASKS[method]] = 0
        idle[..., MASKS[method]] = 0
    base = z.base.copy()
    if method != HEAVY:
        base += z.scarcity
    if method != JOIN:
        base -= z.kit_value
    if method != DUAL:
        base += lam*event
    return base-7*((edge-idle[:, None, :])@beta)


def action(z, method, models, lam, backend, fit):
    if method == OR:
        return match(z.base+z.scarcity-z.kit_value, z.feasible), None
    if method == ROLLOUT:
        return choose(z, 'ModelBased_Scenario_Rollout', {}), None
    if method == ROLLING:
        return rolling_action(z)[0], None
    event = z.ep.event(z) if method != LV else None
    if method == TD:
        score = z.base+z.scarcity-z.kit_value+lam*event
    elif method in (NN, LV):
        m = models[method][fit]
        edge, idle = post_features(z, method == NN, backend, event)
        score = z.base-7*(values(m, edge)-m(idle)[:, None]).clip(-1.6, 1.6)
        if method == NN:
            score = score+z.scarcity-z.kit_value+lam*event
    else:
        score = linear_score(z, method, models[method][fit].parameters[0], lam, backend, event)
    return match(score, z.feasible), event


def load_native(path):
    dll = ctypes.CDLL(str(path))
    dbl = np.ctypeslib.ndpointer(dtype=np.float64, flags='C_CONTIGUOUS')
    i64 = np.ctypeslib.ndpointer(dtype=np.int64, flags='C_CONTIGUOUS')
    i32 = np.ctypeslib.ndpointer(dtype=np.int32, flags='C_CONTIGUOUS')
    dll.paired_means.argtypes = [dbl, i64, ctypes.c_int, ctypes.c_int, dbl]
    dll.paired_means.restype = None
    dll.rolling_partition.argtypes = [ctypes.c_int]*3+[i32]*9
    dll.rolling_partition.restype = ctypes.c_int
    dll.fixed_root_partition.argtypes = [ctypes.c_int]*7+[i32]*3
    dll.fixed_root_partition.restype = ctypes.c_int
    return dll


def build_native(directory):
    v7_rel = Path(os.path.relpath(V7, directory)).as_posix()
    lib = 'p03_native.dll' if os.name == 'nt' else 'p03_native.so'
    env = dict(os.environ, TEMP='.', TMP='.', TMPDIR='.')
    command = ['g++', '-std=c++17', '-O3', '-shared', '-save-temps=obj', '-static', '-static-libgcc', '-static-libstdc++']
    if os.name != 'nt':
        command += ['-fPIC']
    subprocess.run(command+['../rolling_exact.cpp', f'{v7_rel}/bootstrap_v7.cpp', '-o', lib],
                   cwd=directory, env=env, check=True)
    return Path(directory)/lib


def native_partition(duration, feasible, loc, available, release, due, dest, weight):
    nr, nodes, jobs = duration.shape
    data = [np.ascontiguousarray(k, dtype=np.int32) for k in
            (duration, feasible, loc, available, release, due, dest, weight)]
    first = np.full(nr, -1, np.int32)
    cost = NATIVE.rolling_partition(nr, jobs, nodes, *data, first)
    return cost, first


def rolling_action(z):
    ep, t = z.ep, z.t
    i = ep.i
    x = i.tasks[z.pending]
    cols = np.lexsort((z.pending, x[:, 0], x[:, 4]))[:5]
    r, _, o, d, due, kit, _ = x[cols].T
    rr = np.arange(i.n)[:, None, None]
    nodes = np.arange(8)[None, :, None]
    eta1, _, f1 = ep.q(rr, nodes, o, t)
    eta2, _, f2 = ep.q(rr, o, d, t+(np.where(f1, eta1, 0.)+2.)/TICK)
    # All nodes connect in this exact-reference fixture and main simulator graph.
    assert (f1 & f2).all()
    duration = np.maximum(1, np.ceil((eta1+eta2+4.)/TICK)).astype(np.int32)
    can = i.compatible[i.kind[:, None], x[cols, 1]]
    cost, first = native_partition(duration, can, ep.loc, z.avail, r, due, d, 1+(kit>=0))
    assert cost >= 0
    a = np.full(len(z.robots), -1, dtype=int)
    planned = first[z.robots] >= 0
    a[planned] = cols[first[z.robots][planned]]
    # A busy robot's future plan is never committed now. For any currently free
    # robot, planned work is already released and its earliest start is now.
    free = np.flatnonzero(~planned)
    rest = np.setdiff1d(np.arange(len(x)), cols)
    if len(free) and len(rest):
        ix = np.ix_(free, rest)
        extra = match((z.base+z.scarcity-z.kit_value)[ix], z.feasible[ix])
        hit = extra >= 0
        a[free[hit]] = rest[extra[hit]]
    return a, cost


def fits_for(method):
    return FITS if method in FIVE else (None,)


def audit_action(z, a):
    assert a.shape == (len(z.robots),) and np.issubdtype(a.dtype, np.integer)
    assert np.all((a >= -1) & (a < len(z.pending)))
    jj = a[a >= 0]
    assert np.unique(jj).size == len(jj) and z.feasible[np.flatnonzero(a >= 0), jj].all()


def evaluate(i, backend, seed, method, fit):
    ep = Dispatch(i, backend, seed)
    decisions = []
    for t in range(i.horizon):
        if method == ROLLOUT:
            ep.forecast_update(t)
        z = ep.context(t)
        if z is not None:
            a, e = action(z, method, MODELS, DUAL_VALUE, backend, fit)
            audit_action(z, a)
            used = np.flatnonzero(a >= 0)
            decisions.append((t, z.robots[used].tolist(), z.pending[a[used]].tolist()))
            ep.commit(z, a, e)
        ep.accounting(t)
    outcomes = ep.outcomes()
    outcomes['decisions'] = len(decisions)
    outcomes['action_sha256'] = digest(json_bytes(decisions))
    assert not (outcomes['illegal_dispatches'] or outcomes['join_precedence_violations'])
    returns, join, start, _ = i.plugin.schedule(ep.c)
    return dict(method=method, fit=fit, **outcomes), (returns, join, start)


def join_common(i, f, d):
    common = (f[2] <= i.horizon) & (d[2] <= i.horizon)
    n = int(common.sum())
    if not n:
        return dict(n=0, full=None, drop=None)
    values_ = []
    for returns, join, start in (f, d):
        rel = (returns[common]-i.plugin.release[common, None])*TICK
        jensen = rel.max(axis=1).mean()-rel.mean(axis=0).max()
        assert jensen >= -1e-8
        values_.append(dict(jensen_gap_s=max(0., jensen), assembly_queue_s=TICK*(start[common]-join[common]).mean()))
    return dict(n=n, full=values_[0], drop=values_[1])


def init_eval(path, checkpoint_hash):
    global MODELS, DUAL_VALUE, NATIVE
    raw = (HERE/CHECKPOINT).read_bytes()
    assert digest(raw) == checkpoint_hash
    cp = json.loads(raw)
    assert cp['dev_seeds'] == list(DEV) and cp['fit_seeds'] == list(FITS)
    MODELS, DUAL_VALUE = unpack(cp['models']), cp['scarcity_dual']
    NATIVE = load_native(path)


def blind_cell(job):
    assert MODELS is not None and NATIVE is not None
    seed, regime, matrix = job
    assert seed in BLIND
    backend = (matrix+seed-BLIND[0])%3
    i = generate(seed, regime, True, matrix)
    first = audit_initial(i, backend, seed)
    outcomes, join = [], {}
    for method in ARMS if regime else PRINCIPAL:
        for fit in fits_for(method):
            if method == TD and fit != 0:
                row, branch = dict(first_td[0], fit=fit), first_td[1]
            else:
                row, branch = evaluate(i, backend, seed, method, fit)
                if method == TD:
                    first_td = row, branch
            outcomes.append(row)
            if method in (FULL, JOIN):
                join[method, fit] = branch
    common = ([dict(fit=f, **join_common(i, join[FULL, f], join[JOIN, f])) for f in FITS] if regime else [])
    return dict(seed=seed, regime=regime, matrix=matrix, backend=backend, first_pending=first,
                episodes=outcomes, matched_join_cohort=common)


def exact_optimize(i, dist, ids, t, loc, free, completion, scenarios, lower=None, witness=None):
    if len(scenarios) != 2 or t >= exact.REVEAL or witness is not None:
        return V7_OPTIMIZE(i, dist, ids, t, loc, free, completion, scenarios, lower, witness)
    assert t == 0 and exact.REVEAL == 1 and not np.isfinite(completion).any()
    x = i.tasks[ids]
    counts, matrices, routes = [], [], []
    for sc in scenarios:
        rows, paths = [], []
        for r in range(i.n):
            for mask, tag, cost, end, path in exact.route_columns(i, x, dist, r, t, loc, free, sc, True):
                rows.append((r, mask, tag, cost, end))
                paths.append([(r, int(ids[j]), int(s), int(c)) for j, s, c in path])
        matrices.append(np.ascontiguousarray(rows, dtype=np.int32))
        routes.append(paths)
        counts.append(len(rows))
    release = x[:, 0]
    choices = [(-1, *np.flatnonzero((release == 0)&i.compatible[k, x[:, 1]]).tolist())
               if free[r] == 0 else (-1,) for r, k in enumerate(i.kind)]
    # At most two tick-zero jobs in the registered generator. Enumerate by job
    # instead of by robot so duplicates never enter the candidate set.
    jobs0 = np.flatnonzero(release == 0)
    which = [(-1, *(r for r, valid in enumerate(choices) if j in valid)) for j in jobs0]
    assembly = i.plugin.assembly_ticks if (x[:, 5] >= 0).any() else 0
    evaluations = []
    best, path_at_best, objectives_at_best = np.inf, None, None
    for candidate in product(*which):
        taken = [r for r in candidate if r >= 0]
        if len(set(taken)) != len(taken):
            continue
        root = np.full(i.n, -1, dtype=np.int32)
        for j, r in zip(jobs0, candidate):
            if r >= 0:
                root[r] = j
        costs, path_ids = [], []
        for rows in matrices:
            p = np.full(i.n, -1, dtype=np.int32)
            cost = NATIVE.fixed_root_partition(i.n, len(x), i.horizon, len(rows), assembly,
                                               int(i.plugin.release[0]), int(i.plugin.due[0]), rows, root, p)
            costs.append(cost if cost >= 0 else None)
            path_ids.append(p)
        evaluations.append(dict(shared_starts=[(r, int(ids[j])) for r, j in enumerate(root) if j >= 0],
                                conditional_optima=costs))
        if None not in costs and sum(costs) < best:
            best, objectives_at_best = sum(costs), costs
            path_at_best = [[a for k in path for a in table[k]] for path, table in zip(path_ids, routes)]
    assert path_at_best is not None and (lower is None or best >= sum(lower))
    # The mean of these conditional optima is a global lower bound only after
    # minimization across all shared root matchings. The v7 witness MILP is
    # restricted to the minimizing root's optimal scenario paths and must
    # reproduce that bound with independent service-path replay.
    first, cert = V7_OPTIMIZE(i, dist, ids, t, loc, free, completion, scenarios, objectives_at_best, path_at_best)
    assert cert['objective'] == cert['dual_bound'] == best/2
    cert.update(presolve='exhaustive_shared_roots_exact_column_dp_then_witness_milp',
                shared_root_certificate=evaluations, original_route_columns=counts)
    return first, cert


def small_job(index):
    assert MODELS is not None
    n, seed = 6+index%5, EXACT[index]
    gen_key = 83030000+seed
    i = generate(gen_key, 0, True, (seed+n)%3, n, small=True)
    i.horizon = exact.HORIZON
    backend = fabric(0, n)
    initial = Dispatch(i, backend, seed)
    first = initial.context(int(i.tasks[:, 0].min()))
    assert first is not None and first.feasible.any(axis=0).all()
    ids = np.arange(len(i.tasks))

    def solve(scenarios, lower=None, witness=None):
        c = exact_optimize(i, backend.distance, ids, 0, initial.loc, initial.free, initial.c, scenarios, lower, witness)[1]
        assert c['status'] == 0 and c['certified_gap'] == 0 and c['solver_gap'] == 0
        return c

    normal, slow = solve((0,)), solve((1,))
    witness = [c['replayed_path'][0] for c in (normal, slow)] if normal['first_decision'] == slow['first_decision'] else None
    stage = solve((0, 1), (normal['objective'], slow['objective']), witness)
    wait_see = (normal['objective']+slow['objective'])/2
    assert wait_see <= stage['objective']
    results, rolling, counts = {}, {}, [0, 0, 0]

    def audited_dispatch(*a):
        ep = Dispatch(*a)
        episodes.append(ep)
        return ep

    for method in SMALL_ARMS:
        samples = []
        for f in fits_for(method):
            episodes = []
            args = (method, f, MODELS, DUAL_VALUE, audited_dispatch, action, seed)
            # v7's online loop calls the module optimizer. Apply the equivalent
            # decomposition only to its unrevealed rolling MILP and restore it.
            exact.optimize = exact_optimize
            try:
                d, a, dr = exact.online(i, backend, 0, 'deterministic', *args)
                s0, b0, r0 = exact.online(i, backend, 0, 'two_stage', *args)
                s1, b1, r1 = exact.online(i, backend, 1, 'two_stage', *args)
            finally:
                exact.optimize = V7_OPTIMIZE
            assert b0 == b1
            s = (s0+s1)/2
            assert d >= normal['objective'] and s >= stage['objective']
            counts[0] += len(episodes)
            for ep in episodes:
                o = ep.outcomes()
                counts[1] += o['illegal_dispatches']
                counts[2] += o['join_precedence_violations']
            samples.append(dict(fit=f, deterministic_cost=d, two_stage_cost=s, scenario_costs=[s0, s1],
                                deterministic_gap_pct=100*(d/normal['objective']-1),
                                two_stage_gap_pct=100*(s/stage['objective']-1),
                                wait_and_see_gap_pct=100*(s/wait_see-1),
                                deterministic_first_starts=a, stochastic_first_starts=b0))
            if method == 'RollingExact':
                rolling = dict(deterministic=dr, two_stage_scenario_0=r0, two_stage_scenario_1=r1)
        results[method] = samples
    assert not any(counts[1:])
    return dict(seed=seed, workload_key=gen_key, n=n, matrix=(seed+n)%3, first_pending=len(first.pending),
                tasks=i.tasks, fleet=i.kind, initial=i.initial, deterministic=normal, slow_clairvoyant=slow,
                two_stage=stage, wait_and_see=wait_see, rolling=rolling, methods=results,
                online_audit=dict(episodes=counts[0], illegal_dispatches=counts[1], join_precedence_violations=counts[2]))


def fleet_latency():
    outcomes, timings = [], []
    for n, seed in product((10, 50, 100, 300), TIMING):
        i = generate(83040000+seed, 1, True, seed%3, n)
        rng = np.random.default_rng([seed, 9333])
        ep = Dispatch(i, 2, seed)
        t = 31
        elig = np.flatnonzero(i.tasks[:, 0] <= t)
        k = min(len(elig), round(1.5*n))
        skipped = np.setdiff1d(elig, rng.choice(elig, k, replace=False))
        ep.started[skipped] = i.tasks[skipped, 0]
        ep.c[skipped] = t
        for method in rng.permutation(PRINCIPAL).tolist():
            fit = (seed-TIMING[0])%len(FITS) if method in LEARNED else None
            ms, assignments = [], []
            for rep in range(4):
                ep.forecast_error.fill(0.)
                before = perf_counter_ns()
                if method == ROLLOUT:
                    ep.forecast_update(t)
                z = ep.context(t)
                assert z is not None and len(z.robots) == n and len(z.pending) == k
                a, _ = action(z, method, MODELS, DUAL_VALUE, 2, fit)
                elapsed = (perf_counter_ns()-before)*1e-6
                audit_action(z, a)
                assignments.append(a.tolist())
                if rep:
                    ms.append(elapsed)
            assert all(a == assignments[0] for a in assignments)
            row = dict(n=n, seed=seed, method=method, fit=fit, pending=k)
            outcomes.append(dict(**row, repeat_dispatch_audits=4, action_sha256=digest(json_bytes(assignments[0]))))
            timings.append(dict(**row, ms=ms))
    return outcomes, timings


@lru_cache(maxsize=None)
def boot(n):
    return np.random.default_rng([8308, n]).integers(n, size=(10000, n), dtype=np.int64)


def ci(delta):
    a = np.ascontiguousarray(delta, dtype=np.float64)
    if not len(a):
        return None
    out = np.empty(10000, dtype=np.float64)
    NATIVE.paired_means(a, boot(len(a)), len(a), len(out), out)
    return np.percentile(out, [2.5, 97.5])


def signed_rank(delta):
    d = np.round(delta, 10)
    d = d[d != 0]
    r = np.rint(2*rankdata(np.abs(d), method='average')).astype(int)
    total, obs = int(r.sum()), int(r[d > 0].sum())
    freq = np.zeros(total+1, dtype=np.int64)
    freq[0] = 1
    for ri in r:
        freq[ri:] += freq[:-ri].copy()
    hits = int(freq[np.abs(2*np.arange(total+1)-total) >= abs(2*obs-total)].sum())
    denom = 1 << len(d)
    return dict(exact_p=hits/denom, exact_numerator=hits, exact_denominator=denom, nonzero=len(d))


def fixtures():
    assert signed_rank(np.ones(30))['exact_p'] == 2/2**30
    assert signed_rank([0, 1, -1])['exact_p'] == 1 and signed_rank([0, 0])['exact_p'] == 1
    # Absolute data [1,1,2,4] gives doubled midranks [3,3,6,8].
    ranks = np.array([3, 3, 6, 8])
    observed = abs(np.dot([1, -1, -1, -1], ranks))
    rank_expected = sum(abs(np.dot(s, ranks)) >= observed for s in product((-1, 1), repeat=4))/16
    assert signed_rank([1, -1, -2, -4, 0])['exact_p'] == rank_expected
    probe = np.arange(30, dtype=float)
    assert np.allclose(ci(probe), np.percentile(probe[boot(30)].mean(axis=1), [2.5, 97.5]), rtol=0, atol=1e-12)

    score = np.array([[-2., -2., -3.], [-2., -1., 3.], [1., -2., -4.]])
    feasible = np.array([[1, 1, 0], [1, 0, 1], [1, 1, 1]], bool)
    def match_cost(a):
        used = [(r, c) for r, c in enumerate(a) if c >= 0]
        if len(set(c for _, c in used)) != len(used) or not all(feasible[r, c] for r, c in used):
            return np.inf
        return sum(score[r, c] for r, c in used)
    scores = [match_cost(a) for a in product(range(-1, 3), repeat=3)]
    a = match(score, feasible)
    audited_match_cost = match_cost(a)
    assert audited_match_cost == min(scores) and np.array_equal(a, match(score, feasible))
    assert np.array_equal(match(np.zeros((2, 2)), np.ones((2, 2), bool)), [0, 1])

    # If both co-critical siblings improve from 5 to 2, single-edge gain is
    # zero for either alone but true joint gain is 3 with the other two at 1.
    orig, change0, change1, both = ([5, 5, 1, 1], [2, 5, 1, 1], [5, 2, 1, 1], [2, 2, 1, 1])
    real = max(orig)-max(both)
    sum_proxy = 2*max(orig)-max(change0)-max(change1)
    assert real == 3 and sum_proxy == 0

    duration = 1+(np.arange(24).reshape(2, 4, 3)*7)%5
    feasible = np.array([[1, 0, 1], [1, 1, 1]], bool)
    loc, avail, rel, due, dest, w = map(np.asarray, ([1, 3], [0, 2], [0, 1, 0], [2, 5, 4], [1, 0, 3], [2, 1, 2]))
    routes = []
    for perm in permutations(range(3)):
        for cut in range(4):
            cost, starts = 0, []
            for rid, seq in enumerate((perm[:cut], perm[cut:])):
                t, node = avail[rid], loc[rid]
                starts.append(seq[0] if seq else -1)
                for q in seq:
                    if not feasible[rid, q]:
                        cost = np.inf
                    t = max(t, rel[q])+duration[rid, node, q]
                    node = dest[q]
                    cost += w[q]*(t-rel[q]+2*max(0, t-due[q]))
            routes.append((cost, starts))
    c, first = native_partition(duration, feasible, loc, avail, rel, due, dest, w)
    assert c == min(c_ for c_, _ in routes) and (c, first.tolist()) in routes
    old_fixture = exact.check_exact_fixture()
    exact.optimize = exact_optimize
    try:
        dp_fixture = exact.check_exact_fixture()
    finally:
        exact.optimize = V7_OPTIMIZE
    assert dp_fixture == old_fixture
    return dict(matching=dict(objective=audited_match_cost, action=a, all_idle_feasible=True),
                join_nonadditivity=dict(sum_single_edge_gain=sum_proxy, true_joint_gain=real),
                rolling=dict(objective=c, first_jobs=first, enumeration_agrees=True),
                signed_rank_tied_fixture_p=rank_expected, native_bootstrap_numpy_agrees=True,
                v7_exact=old_fixture, fixed_root_decomposition_agrees=True)


def stats(cells, exact_cells):
    records = {}
    for cell in cells:
        by_method = defaultdict(list)
        for ep in cell['episodes']:
            by_method[ep['method']].append(ep)
        key = cell['seed'], cell['regime'], cell['matrix']
        records[key] = by_method
    assert len(records) == 270
    regimes = {'Surge + Mix Shift': (1, 2), 'Surge': (1,), 'Mix Shift': (2,), 'Steady': (0,)}

    @lru_cache(maxsize=None)
    def levels(method, metric, regime_ids, fit):
        def value(s, r, m):
            eps = records[s, r, m][method]
            assert len(eps) == len(fits_for(method))
            v = [e[metric] for e in eps if (fit is None or fit == e['fit']) and e[metric] is not None]
            return np.mean(v) if v else np.nan
        return np.asarray([[value(s, r, m) for r, m in product(regime_ids, range(3))] for s in BLIND])

    def seed_summary(v, seeds=BLIND, keep=False):
        counts = np.isfinite(v).sum(axis=1)
        use = counts > 0
        per_seed = np.nansum(v[use], axis=1)/counts[use]
        data = dict(mean=per_seed.mean() if len(per_seed) else None, ci=ci(per_seed),
                    n=len(per_seed), defined_cells=int(counts.sum()))
        if keep:
            data.update(seed_values=dict(zip(np.asarray(seeds)[use].tolist(), per_seed)), cell_counts=dict(zip(seeds, counts)))
        return data

    def spread(fit_rows):
        x = [r['mean'] for r in fit_rows]
        return dict(fit_min=min(x), fit_max=max(x), fit_sd=np.std(x, ddof=1), fit_sample_variance=np.var(x, ddof=1))

    mix = (1, 2)
    prim = []
    for name, ref, endpoint, favorable in PRIMARY:
        s = seed_summary(levels(FULL, endpoint, mix, None)-levels(ref, endpoint, mix, None), keep=True)
        assert s['n'] == 30 and s['defined_cells'] == 180
        prim.append(dict(id=name, comparator=ref, endpoint=endpoint, favorable_sign=favorable,
                         **s, **signed_rank(list(s['seed_values'].values()))))
    p_adj = 0.
    for j, row in enumerate(sorted(prim, key=lambda r: r['exact_p'])):
        p_adj = max(p_adj, min(1., (len(PRIMARY)-j)*row['exact_p']))
        row.update(holm_p=p_adj, superiority=p_adj <= .05 and row['mean']*row['favorable_sign'] > 0)

    panel = {}
    for name, reg in regimes.items():
        panel[name] = {}
        for m in ARMS if name != 'Steady' else PRINCIPAL:
            panel[name][m] = {}
            for metric in METRICS:
                data = seed_summary(levels(m, metric, reg, None))
                if m in FIVE:
                    draws = [dict(fit=f, **seed_summary(levels(m, metric, reg, f))) for f in FITS]
                    data.update(fits=draws, **spread(draws))
                panel[name][m][metric] = data

    mechanisms = {}
    for drop in DROPS:
        mechanisms[drop] = {}
        for metric in MECHANISM:
            delta = levels(FULL, metric, mix, None)-levels(drop, metric, mix, None)
            s = seed_summary(delta, keep=True)
            by_fit = [dict(fit=f, **seed_summary(levels(FULL, metric, mix, f)-levels(drop, metric, mix, f))) for f in FITS]
            mechanisms[drop][metric] = dict(**s, fits=by_fit, **spread(by_fit))
    join = {}
    for metric in ('jensen_gap_s', 'assembly_queue_s'):
        by_seed = defaultdict(list)
        n = 0
        for cell in cells:
            for row in cell['matched_join_cohort']:
                if row['n']:
                    by_seed[cell['seed']].append([row['full'][metric], row['drop'][metric]])
                    n += row['n']
        z = np.array([np.mean(by_seed[s], axis=0) for s in BLIND])
        d = z[:, 0]-z[:, 1]
        join[metric] = dict(full=z[:, 0].mean(), drop=z[:, 1].mean(), mean=d.mean(), ci=ci(d), paired_kit_observations=n,
                            matched_seed_cell_fit_cohorts=sum(map(len, by_seed.values())), n=len(z))

    small = {}
    for tag in ('deterministic', 'two_stage', 'wait_and_see'):
        small[tag] = {}
        per_case = {}
        for m in SMALL_ARMS:
            table = np.asarray([[r[f'{tag}_gap_pct'] for r in c['methods'][m]] for c in exact_cells])
            case_avgs = table.mean(axis=1)
            per_case[m] = case_avgs
            small[tag][m] = dict(mean=case_avgs.mean(), max_instance_mean=case_avgs.max(),
                                 fit_means=table.mean(axis=0), ci=ci(case_avgs))
        d = per_case[FULL]-per_case[NN]
        small[tag]['paired_SG_minus_NN'] = dict(mean=d.mean(), ci=ci(d), seed_deltas=dict(zip(EXACT, d)))
    full = panel['Surge + Mix Shift'][FULL]
    low = full['kits']['fit_sd'] <= .20 and full['tardiness_s']['fit_sd'] <= 3.0
    verdict = dict(go=bool(prim[0]['superiority'] and prim[1]['superiority'] and low), low_variance=bool(low),
                   h1=prim[0]['superiority'], h2=prim[1]['superiority'], thresholds=dict(kits=.20, tardiness_s=3.0))
    return dict(primary=prim, panel=panel, mechanisms=mechanisms, matched_join=join, exact=small, decision=verdict)


def registration():
    assert not (HERE/MANIFEST).exists() and not (HERE/CHECKPOINT).exists(), 'Refusing to overwrite original preregistration'
    sources = source_hashes()
    with ProcessPoolExecutor(max_workers=WORKERS) as pool:
        cp = train_checkpoint(pool)
    save(CHECKPOINT, cp)
    manifest = dict(protocol_sha256=PROTOCOL_SHA256, checkpoint_sha256=digest(cp), source_sha256=sources,
                    seeds=dict(dev=DEV, confirmation=BLIND, exact_labels=EXACT, latency_labels=TIMING,
                               excluded_archival_labels=[[3001, 3010], [5001, 5030]]),
                    status='registered_before_evaluation_generation',
                    checkpoint_gate='separate DEV-only process; all evaluation entry points require this export')
    save(MANIFEST, json_bytes(manifest, indent=2))
    print('DEV-only freeze: '+manifest['checkpoint_sha256'], flush=True)


def verify_registration(creating_amendment=False):
    raw = (HERE/MANIFEST).read_bytes()
    manifest = json.loads(raw)
    assert manifest['protocol_sha256'] == PROTOCOL_SHA256
    cp = (HERE/CHECKPOINT).read_bytes()
    assert manifest['checkpoint_sha256'] == digest(cp), 'Registered checkpoint changed'
    correction = HERE/AMENDMENT
    live = source_hashes()
    if creating_amendment:
        assert not correction.exists(), 'Refusing to overwrite original correction record'
        changed = {p for p in live if live[p] != manifest['source_sha256'][p]}
        assert changed == {(HERE/f).relative_to(ROOT).as_posix() for f in ('run_p03_v8.py', 'rolling_exact.cpp')}
        for current, archive in [('run_p03_v8.py', 'aborted_original_runner.py'),
                                 ('rolling_exact.cpp', 'aborted_original_rolling.cpp')]:
            assert digest((HERE/archive).read_bytes()) == manifest['source_sha256'][(HERE/current).relative_to(ROOT).as_posix()]
        note = dict(original_registration_sha256=digest(raw), checkpoint_sha256=digest(cp),
                    source_sha256=live, original_sources_archived=True,
                    timing='after first generation and solver abort; no blinded policy statistics viewed',
                    failure='HiGHS 15 second timeout in full (10 jobs, two-stage) extensive form; no result written',
                    correction='equivalent exhaustive shared-root path-column DP with replayed HiGHS witness MILP; no seed, policy, model, analysis or verdict change')
        save(AMENDMENT, json_bytes(note, indent=2))
        return manifest, cp
    if correction.exists():
        note = json.loads(correction.read_bytes())
        assert note['original_registration_sha256'] == digest(raw) and note['checkpoint_sha256'] == digest(cp)
        assert note['source_sha256'] == live, 'Correction sources changed'
        manifest['exact_solver_correction'] = note
    else:
        assert manifest['source_sha256'] == live, 'Registered sources changed'
    return manifest, cp


def fixture_interface(raw):
    cp = json.loads(raw)
    # DEV-only decision check for the exported integration interface and causal invariance.
    i, b = dev_case(DEV[0], 0)
    ep = Dispatch(i, b, DEV[0])
    t = int(i.tasks[:, 0].min())
    z = ep.context(t)
    expected = [action(z, FULL, MODELS, DUAL_VALUE, b, f)[0] for f in FITS]
    for f, a in zip(FITS, expected):
        assert np.array_equal(a, FrozenSGLADP(fit_seed=f).act(z, b))
    future = i.tasks[:, 0] > t
    i.tasks[future, 0] += 17
    nonmandatory = future.copy()
    nonmandatory[i.plugin.branches[:, 0]] = False
    i.tasks[nonmandatory, 1] = (i.tasks[nonmandatory, 1]+1)%3
    i.noise[:] += 3
    z2 = ep.context(t)
    for f, a in zip(FITS, expected):
        assert np.array_equal(a, FrozenSGLADP(fit_seed=f).act(z2, b))
    return dict(checkpoint_bytes=digest(raw), fits_checked=FITS,
                advanced_future_releases=int(future.sum()), changed_hidden_task_classes=int(nonmandatory.sum()),
                changed_unrealized_travel_noise=True, causal_and_export_actions_equal=True,
                dev_transitions=cp['dev_transitions'])


def one_pass(manifest, frozen, number):
    global NATIVE
    begin = perf_counter()
    with ProcessPoolExecutor(max_workers=WORKERS) as pool:
        replay = train_checkpoint(pool)
    assert replay == frozen, 'DEV training does not reproduce registered checkpoint bytes'
    cp_at = perf_counter()-begin
    print(f'Pass {number}: DEV verified before evaluation ({cp_at:.2f} s)', flush=True)
    with TemporaryDirectory(prefix='p03_native_', dir=HERE) as stage:
        lib = build_native(stage)
        init_eval(lib, manifest['checkpoint_sha256'])
        try:
            checks = fixtures()
            checks['s4_interface'] = fixture_interface(replay)
            with ProcessPoolExecutor(max_workers=WORKERS, initializer=init_eval,
                                     initargs=(lib, manifest['checkpoint_sha256'])) as pool:
                small = [pool.submit(small_job, j) for j in range(len(EXACT))]
                blind = pool.map(blind_cell, product(BLIND, range(3), range(3)), chunksize=1)
                cells = list(blind)
                exact_cells = [f.result() for f in small]
            evaluated_at = perf_counter()-begin
            scale, timing = fleet_latency()
            estimates = stats(cells, exact_cells)
        finally:
            if os.name == 'nt':
                import _ctypes
                _ctypes.FreeLibrary(NATIVE._handle)
            NATIVE = None
    episodes = [e for c in cells for e in c['episodes']]
    audit = dict(blind_preflights=len(cells), exact_preflights=len(exact_cells),
                 dev_trace_preflights=len(json.loads(frozen)['dev_trace_preflights']),
                 blind_episode_records=len(episodes), blind_executed_episodes=sum(e['method'] != TD or e['fit'] == 0 for e in episodes),
                 exact_online_episodes=sum(c['online_audit']['episodes'] for c in exact_cells),
                 latency_decision_audits=sum(t['repeat_dispatch_audits'] for t in scale),
                 illegal_dispatches=sum(e['illegal_dispatches'] for e in episodes)+sum(c['online_audit']['illegal_dispatches'] for c in exact_cells),
                 join_precedence_violations=sum(e['join_precedence_violations'] for e in episodes)+sum(c['online_audit']['join_precedence_violations'] for c in exact_cells),
                 adjusted_instances=0, zero_gap_reference_counts=dict(deterministic=len(exact_cells), two_stage=len(exact_cells)))
    assert not (audit['illegal_dispatches'] or audit['join_precedence_violations'])
    elapsed = perf_counter()-begin
    outcome = dict(registration=manifest, checkpoint=json.loads(frozen), fixtures=checks, audit=audit,
                   workload=dict(regimes=REGIMES, matrices=MATRICES, backends=BACKENDS), cases=cells,
                   exact_cases=exact_cells, stats=estimates, untimed_latency_actions=scale)
    raw = json_bytes(outcome)
    print(f'Pass {number}: {audit["blind_executed_episodes"]} blind episodes; {audit["exact_online_episodes"]} exact policy replays; '
          f'{elapsed:.2f} s to estimates. Untimed SHA-256 {digest(raw)}', flush=True)
    totals = dict(pass_number=number, dev_seconds=cp_at, through_evaluation_seconds=evaluated_at,
                  seconds=perf_counter()-begin, untimed_sha256=digest(raw))
    return raw, outcome, totals, timing


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--freeze-dev', action='store_true', help='register sources and create the DEV-only checkpoint')
    parser.add_argument('--register-exact-correction', action='store_true', help='freeze equivalent solver correction before rerunning')
    args = parser.parse_args()
    precheck()
    if args.freeze_dev:
        registration()
        return
    if args.register_exact_correction:
        verify_registration(creating_amendment=True)
        return
    manifest, frozen = verify_registration()
    start = perf_counter()
    begin = one_pass(manifest, frozen, 1)
    confirm = one_pass(manifest, frozen, 2)
    assert begin[0] == confirm[0], 'Untimed outcome bytes differ between synchronous passes'
    assert not list(HERE.glob('p03_native_*')), 'Native temporary build remains'
    _, payload, pass1, times1 = begin
    _, _, pass2, times2 = confirm
    result = dict(untimed_sha256=pass1['untimed_sha256'], deterministic=payload,
                  verification=dict(parity=True, temporary_builds_removed=True, pass_results=[pass1, pass2]),
                  runtime=dict(double_run_seconds=perf_counter()-start, workers=WORKERS, logical_cores=os.cpu_count(),
                               python=sys.version.split()[0], numpy=np.__version__, scipy=scipy.__version__),
                  timings=[times1, times2])
    save('result.json', json_bytes(result))
    print(f'Bit-exact two-pass parity verified in {result["runtime"]["double_run_seconds"]:.2f} s', flush=True)


if __name__ == '__main__':
    main()
