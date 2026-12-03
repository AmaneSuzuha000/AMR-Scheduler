"""Exact path-column projection of the deterministic and two-stage time expansions."""
from itertools import permutations, product
import warnings

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from kitting import ForkJoinFourBranch
from l4_core import Instance, TICK, fabric, generate, match

SLOW = 1.30
HORIZON = 50
REVEAL = 1


class SmallTransport:
    """A service commits at its start, including the travel regime on both legs."""

    def __init__(self, base, scenario):
        self.distance = base.distance
        self.scenario = scenario
        self.multiplier = 1.

    def at(self, t):
        self.multiplier = scale(t, self.scenario)

    def batch(self, speed, origin, dest, t):
        eta = self.distance[origin, dest]/speed*self.multiplier
        return eta, eta, np.isfinite(eta)


def scale(t, scenario):
    return SLOW if scenario == 1 and t >= REVEAL else 1.


def objective(i, completion, ids):
    x = i.tasks[ids]
    c = completion[ids]
    total = np.sum(c-x[:, 0]+2*np.maximum(c-x[:, 4], 0))
    for kit in np.unique(x[x[:, 5] >= 0, 5]):
        ends = completion[i.plugin.branches[kit]]
        end = ends[np.isfinite(ends)].max()+i.plugin.assembly_ticks
        total += end-i.plugin.release[kit]+2*max(0, end-i.plugin.due[kit])
    return float(total)


def dominated(a, b, dim):
    return all(a[j] <= b[j] for j in range(dim))


def retain(group, candidate, dim):
    if not any(dominated(row, candidate, dim) for row in group):
        group[:] = [row for row in group if not dominated(candidate, row, dim)]
        group.append(candidate)


def route_columns(i, x, distance, robot, t, loc, free, scenario, shared_root):
    """Generate undominated earliest time-expanded paths, retaining each root action."""
    assert len(i.plugin.branches) == 1
    # A label carries last service completion, sum of job cost, last kit branch return and its replay path.
    # For a fixed job sequence after reveal all service durations are stationary. Before reveal,
    # a later start cannot finish earlier since the slow multiplier only increases at reveal.
    # For a fixed visited subset, last location and root tag, earlier/cheaper labels dominate.
    h = i.horizon
    c = len(x)
    compat = tuple(np.flatnonzero(i.compatible[i.kind[robot], x[:, 1]]).tolist())
    begin, origin = max(t, int(free[robot])), int(loc[robot])
    pickup, drop = x[:, 2], x[:, 3]
    seconds = (distance[:, pickup]+distance[pickup, drop])/i.speed[robot]
    normal, slow = (np.ceil((seconds*mult+4)/TICK).astype(int).tolist() for mult in (1., SLOW))
    releases, drops, dues, kits = (x[:, j].tolist() for j in (0, 3, 4, 5))
    last = [h-i.plugin.assembly_ticks if k >= 0 else h for k in kits]
    labels = [{} for _ in range(1 << c)]
    labels[0][(-1, origin)] = [(begin, 0, 0, ())]
    for visited in range(1 << c):
        if not labels[visited]:
            continue
        for (root, p), group in labels[visited].items():
            for end, cost, kit_end, path in group:
                for j in compat:
                    bit = 1 << j
                    if visited & bit:
                        continue
                    first = max(end, releases[j])
                    starts = (0, REVEAL) if shared_root and visited == 0 and first == 0 else (first,)
                    for s in starts:
                        duration = slow[p][j] if scenario == 1 and s >= REVEAL else normal[p][j]
                        c_j = s+duration
                        if c_j > last[j]:
                            continue
                        first_tag = j if shared_root and s < REVEAL else root
                        candidate = (c_j, cost+c_j-releases[j]+2*max(0, c_j-dues[j]),
                                     max(kit_end, c_j) if kits[j] >= 0 else kit_end, (*path, (j, s, c_j)))
                        retained = labels[visited | bit].setdefault((first_tag, drops[j]), [])
                        retain(retained, candidate, 3)
    for visited, lab in enumerate(labels):
        final = {}
        for (tag, _), rows in lab.items():
            for _, cost, kit_end, path in rows:
                retain(final.setdefault(tag, []), (cost, kit_end, path), 2)
        for tag, rows in final.items():
            for cost, kit_end, path in rows:
                yield visited, tag, cost, kit_end, path


def optimize(i, distance, ids, t, loc, free, completion, scenarios, lower_bounds=None, optimal_paths=None):
    """One integral path per robot and scenario, plus shared first-stage service variables."""
    x = i.tasks[ids]
    cost, uppers, kind = [], [], []
    lb, ub, ri, ci, val = [], [], [], [], []
    chance = 1/len(scenarios)

    def var(price=0., high=1., binary=False):
        j = len(cost)
        cost.append(price)
        uppers.append(high)
        kind.append(int(binary))
        return j

    def row(lo=-np.inf, hi=np.inf):
        j = len(lb)
        lb.append(lo)
        ub.append(hi)
        return j

    def add(r, c, v):
        ri.append(r)
        ci.append(c)
        val.append(v)

    kit_jobs = x[:, 5] >= 0
    active = bool(kit_jobs.any())
    committed = completion[i.plugin.branches[0]]
    kit_min = max(0, np.max(committed[np.isfinite(committed)], initial=0))+i.plugin.assembly_ticks
    share = len(scenarios) == 2 and t < REVEAL
    all_paths = []
    shared = {}
    for k, sc in enumerate(scenarios):
        coverage = [row(1, 1) for _ in ids]
        lower = row(lower_bounds[k]+(i.plugin.release[0] if active else 0)) if lower_bounds else None
        finish = var(chance, i.horizon) if active else None
        if active:
            add(row(kit_min), finish, 1)
            late = var(2*chance, np.inf)
            r = row(-i.plugin.due[0])
            add(r, late, 1)
            add(r, finish, -1)
            if lower is not None:
                add(lower, finish, 1)
                add(lower, late, 2)
        paths = []
        for robot in range(i.n):
            route = row(1, 1)
            cap = row(0) if active else None
            if active:
                add(cap, finish, 1)
            root_rows = {}
            if optimal_paths is not None:
                assert share and lower_bounds is not None
                # Matched independent optimum roots give an optimal feasible witness for the extensive form.
                # Certified elimination: keep the witness columns; the independent optima lower-bound every pruned schedule.
                mapping = {j: c for c, j in enumerate(ids)}
                path = tuple((mapping[j], s, end) for a, j, s, end in optimal_paths[k] if a == robot)
                tag = path[0][0] if path and path[0][1] < REVEAL else -1
                cost_j = sum(end-x[j, 0]+2*max(0, end-x[j, 4]) for j, _, end in path)
                kit_end = max((end for j, _, end in path if kit_jobs[j]), default=0)
                columns = ((None, tag, cost_j, kit_end, path),)
            else:
                columns = route_columns(i, x, distance, robot, t, loc, free, sc, share)
            for _, tag, cost_j, kit_end, path in columns:
                v = var(chance*cost_j, binary=True)
                paths.append((v, robot, path))
                add(route, v, 1)
                if lower is not None and cost_j:
                    add(lower, v, cost_j)
                for j, _, _ in path:
                    add(coverage[j], v, 1)
                if active and kit_end:
                    add(cap, v, -(kit_end+i.plugin.assembly_ticks))
                if tag >= 0:
                    if tag not in root_rows:
                        key = (robot, tag)
                        if key not in shared:
                            shared[key] = var(binary=True)
                        root_rows[tag] = row(0, 0)
                        add(root_rows[tag], shared[key], -1)
                    add(root_rows[tag], v, 1)
        all_paths.append(paths)
    assert not share or optimal_paths is not None or len(shared) == sum(1 for r, j in product(range(i.n), range(len(x)))
                                         if free[r] == 0 and x[j, 0] == 0 and i.compatible[i.kind[r], x[j, 1]])
    mat = coo_matrix((val, (ri, ci)), shape=(len(lb), len(cost))).tocsc()
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore', message='Unrecognized options detected.*')
        sol = milp(np.asarray(cost), integrality=np.asarray(kind), bounds=Bounds(0, uppers),
                   constraints=LinearConstraint(mat, lb, ub),
                   options={'mip_rel_gap': 0., 'mip_feasibility_tolerance': 1e-8, 'time_limit': 15., 'threads': 1})
    if sol.status != 0 or sol.x is None or sol.mip_gap > 1e-8:
        raise RuntimeError((i.n, t, scenarios, len(ids), sol.status, sol.message, getattr(sol, 'mip_gap', None)))
    offset = float(i.plugin.release[0]) if active else 0.
    first, replayed, schedules = [], [], []
    for sc, paths in zip(scenarios, all_paths):
        position, available, done = loc.copy(), free.copy(), completion.copy()
        visited = set()
        starts = []
        for v, robot, path in paths:
            if sol.x[v] <= .5:
                continue
            for j, s, end in path:
                job = ids[j]
                r, k, o, d, *_ = i.tasks[job]
                assert job not in visited and s >= max(r, t, available[robot])
                assert i.compatible[i.kind[robot], k]
                duration = np.ceil(((distance[position[robot], o]+distance[o, d])/i.speed[robot]*scale(s, sc)+4)/TICK)
                assert end == s+duration and end <= i.horizon
                position[robot], available[robot], done[job] = d, end, end
                visited.add(job)
                starts.append((int(robot), int(job), int(s), int(end)))
        assert visited == set(ids.tolist())
        if active:
            ends = done[i.plugin.branches[0]]
            assert np.max(ends[np.isfinite(ends)])+i.plugin.assembly_ticks <= i.horizon
        replayed.append(objective(i, done, ids))
        first.append([(r, j) for r, j, s, _ in starts if s == t])
        schedules.append(starts)
    if len(first) == 2:
        assert first[0] == first[1]
    actual = float(np.mean(replayed))
    solver_dual = float(sol.mip_dual_bound-offset)
    # Integer scenario costs put the expected objective on a lattice of step 1/len(scenarios).
    # In the witness-restricted presolve, certify the original domain with the independent lower bound.
    raw_dual = float(np.mean(lower_bounds)) if optimal_paths is not None else solver_dual
    dual = float(np.ceil((raw_dual-1e-6)*len(scenarios))/len(scenarios))
    assert abs(actual-(sol.fun-offset)) < 1e-6 and actual == dual, (actual, sol.fun, raw_dual, offset, scenarios, i.n)
    return first[0], dict(status=int(sol.status), certified_gap=0., solver_gap=float(sol.mip_gap), objective=actual, dual_bound=dual,
                          raw_dual_bound=raw_dual, highs_dual_bound=solver_dual,
                          presolve='compatible_certified_scenario_optima' if optimal_paths is not None else 'full_route_column_domain',
                          replayed_objectives=replayed, scenarios=scenarios, nodes=int(sol.mip_node_count),
                          variables=len(cost), constraints=len(lb), shared_service_variables=len(shared),
                          replayed_path=schedules, first_decision=first[0])


def online(i, distance, scenario, treatment, method, fit, models, lam, dispatch, policy, seed):
    transport = SmallTransport(distance, scenario)
    ep = dispatch(i, transport, seed)
    steps = []
    decisions = []
    for t in range(i.horizon):
        transport.at(t)
        z = ep.context(t)
        if z is None or not z.feasible.any():
            continue
        if method == 'RollingExact':
            supported = (0, 1) if treatment == 'two_stage' and t < REVEAL else (scenario,)
            chosen, cert = optimize(i, transport.distance, z.pending, t, ep.loc, ep.free, ep.c, supported)
            steps.append(dict(t=t, status=cert['status'], objective=cert['objective'], dual_bound=cert['dual_bound'],
                              solver_gap=cert['solver_gap'], first_decision=chosen))
            jobs = {r: j for r, j in chosen}
            cols = {j: c for c, j in enumerate(z.pending)}
            a = np.array([cols[jobs[r]] if r in jobs else -1 for r in z.robots])
            event = None
        elif t >= 8:
            dedicated = i.kind[z.robots, None] == i.tasks[z.pending, 1]
            a = match(z.duration-100, z.feasible & dedicated)
            event = None
        else:
            a, event = policy(z, method, models, lam, 0, fit)
        rows = np.flatnonzero(a >= 0)
        decisions.extend((int(z.robots[r]), int(z.pending[a[r]]), t) for r in rows)
        ep.commit(z, a, event)
        if np.isfinite(ep.c).all():
            break
    assert np.all(ep.c <= i.horizon) and np.all(i.plugin.schedule(ep.c)[3] <= i.horizon)
    return objective(i, ep.c, np.arange(len(i.tasks))), [d for d in decisions if d[2] == 0], steps


def check_exact_fixture():
    """Non-sampled two-robot fixture. Exhaust all partitions, orders and shared first decisions."""
    x = np.array([[0, 0, 1, 0, 7, 0, 0], [0, 1, 3, 0, 7, 0, 1],
                  [1, 2, 6, 0, 7, 0, 2], [1, 0, 4, 0, 7, 0, 3]])
    i = Instance(x, ForkJoinFourBranch([0], [9], [[0, 1, 2, 3]], None), np.zeros((4, 2, 2)),
                 np.array([0, 1]), np.array([1.24, 1.02]), np.array([6, 1]), np.ones((3, 3), bool), 32)
    dist = fabric(0, 2).distance
    minima = []
    for sc in (0, 1):
        roots = {}
        for sequence in permutations(range(4)):
            for split in range(5):
                for delay in product(range(2), repeat=2):
                    ends, root = np.zeros(4, int), []
                    for robot, route in enumerate((sequence[:split], sequence[split:])):
                        t, p = delay[robot], i.initial[robot]
                        for job in route:
                            r, _, o, d, *_ = x[job]
                            t = max(t, r)
                            if t == 0:
                                root.append((robot, job))
                            mult = 1.30 if sc and t else 1.
                            t += int(np.ceil(((dist[p, o]+dist[o, d])*mult/i.speed[robot]+4)/10))
                            ends[job], p = t, d
                    end = ends.max()+2
                    cost = np.sum(ends-x[:, 0]+2*np.maximum(ends-x[:, 4], 0))+end+2*max(end-9, 0)
                    tag = tuple(root)
                    roots[tag] = min(roots.get(tag, np.inf), cost)
        minima.append(roots)
    expected = [min(m.values()) for m in minima]
    nonanticipative = min((minima[0][tag]+minima[1][tag])/2 for tag in minima[0])
    args = (i, dist, np.arange(4), 0, i.initial, np.zeros(2, int), np.full(4, np.inf))
    det = [optimize(*args, (sc,))[1]['objective'] for sc in (0, 1)]
    two = optimize(*args, (0, 1), expected)[1]['objective']
    assert det == expected == [25, 32] and two == nonanticipative == 29.
    return dict(fixture='two robots, four branches', separate=det,
                extensive=two, wait_and_see=float(np.mean(det)), independent_enumeration_agrees=True)


def exact_panel(index, models, lam, target, dispatch, policy):
    n = 6+index%5
    seed = 5021+index
    # The source generator uses a single key. Translate this panel's namespace to a disjoint stream.
    i = generate(7305*10000+seed, 0, True, (seed+n)%3, n, small=True)
    i.horizon = HORIZON
    backend = fabric(0, n)
    initial = dispatch(i, backend, seed)
    ids = np.arange(len(i.tasks))
    first = initial.context(int(i.tasks[:, 0].min()))
    assert first is not None and first.feasible.any(axis=0).all()
    def solve(scenarios, lower=None, witness=None):
        return optimize(i, backend.distance, ids, 0, initial.loc, initial.free, initial.c, scenarios, lower, witness)[1]
    normal, slow = solve((0,)), solve((1,))
    witness = [normal['replayed_path'][0], slow['replayed_path'][0]] if normal['first_decision'] == slow['first_decision'] else None
    stage = solve((0, 1), (normal['objective'], slow['objective']), witness)
    wait_and_see = (normal['objective']+slow['objective'])/2
    assert wait_and_see <= stage['objective']+1e-7
    results = {}
    rolling = {}
    for method in (target, 'Unconstrained_NNVFA', 'Analytical_OR', 'RollingExact', 'LVFA'):
        samples = []
        for fit in (range(5) if method in models else (None,)):
            d, a0, dr = online(i, backend, 0, 'deterministic', method, fit, models, lam, dispatch, policy, seed)
            s0, b0, r0 = online(i, backend, 0, 'two_stage', method, fit, models, lam, dispatch, policy, seed)
            s1, b1, r1 = online(i, backend, 1, 'two_stage', method, fit, models, lam, dispatch, policy, seed)
            assert b0 == b1
            s = (s0+s1)/2
            assert d >= normal['objective']-1e-7 and s >= stage['objective']-1e-7
            samples.append(dict(fit=fit, deterministic_cost=d, scenario_costs=[s0, s1], two_stage_cost=s,
                                deterministic_gap_pct=100*(d/normal['objective']-1),
                                two_stage_gap_pct=100*(s/stage['objective']-1),
                                wait_and_see_gap_pct=100*(s/wait_and_see-1),
                                deterministic_first_starts=a0, stochastic_first_starts=b0))
            if method == 'RollingExact':
                rolling=dict(deterministic=dr, two_stage_scenario_0=r0, two_stage_scenario_1=r1)
        results[method] = samples
    return dict(seed=seed, workload_key=7305*10000+seed, n=n, matrix=(seed+n)%3, first_pending=len(first.pending),
                tasks=i.tasks, fleet=i.kind, initial=i.initial, deterministic=normal, slow_clairvoyant=slow,
                two_stage=stage, wait_and_see=wait_and_see, rolling=rolling, methods=results)
