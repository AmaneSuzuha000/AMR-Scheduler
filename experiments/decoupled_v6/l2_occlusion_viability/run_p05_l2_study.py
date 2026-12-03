"""Rebuild and run the complete P05 panel in one Windows process."""
from __future__ import annotations

import ctypes as ct
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter

os.environ['OMP_NUM_THREADS'] = '1'
os.environ['MKL_NUM_THREADS'] = '1'
os.environ['OPENBLAS_NUM_THREADS'] = '1'
import numpy as np
from scipy.stats import rankdata
import torch
from torch import nn

ROOT = Path(__file__).resolve().parent
SCENES = ('Head-on corridor', 'Occluded junction', 'Six-AGV plaza', 'Precision docking')
CONTROLLERS = ('AdaptiveTrafficShield', 'ORCA_Hetero', 'BVC_Hetero', 'CBF_QP_Formal', 'ShortHorizon_MPC',
               'OccReach_BackupCBF_Filter', 'OccReach_Viability_MPC', 'Hybrid_BVC_ORCA_OccGuard',
               'GCBF_Plus_Proxy', 'GCBF_Plus_Proxy_Backup')
FAULTS = ('nominal', 'speed_plus_30pct', 'dropout', 'combined')
FORMAL = (5, 6, 9)
METRICS = ('pair_clearance_m', 'wall_clearance_m', 'intruder_clearance_m', 'stall_vehicle_s', 'mutual_stop_s',
           'livelock_vehicle_s', 'queue_vehicle_s', 'max_queue_s', 'time_s', 'travel_vehicle_m', 'completion_sum_s',
           'first_interval_s', 'certificate_lower_m', 'contacts', 'unresolved', 'completed', 'infeasible', 'rejected',
           'shifted', 'retention_fail', 'belief_miss_checks', 'contradictory_detections', 'dropped_visible_reports',
           'attempts', 'failures', 'recovered', 'aborted', 'initial_feasible', 'first_a', 'first_b', 'ticks',
           'neural_overrides', 'accepted_certificates')
DEV = tuple(range(2001, 2011))
OOD = tuple(range(3001, 3011))
EGO, MAX_EDGES, EDGE, HIDDEN = 8, 20, 10, 16
GRAPH = EGO + MAX_EDGES * EDGE
PTR = ct.POINTER(ct.c_double)


def pointer(a):
    return a.ctypes.data_as(PTR)


def world(seed, scene):
    if seed not in (*DEV, *OOD):
        raise ValueError(f'seed outside the P05 protocol: {seed}')
    rng = np.random.default_rng(np.random.SeedSequence([seed, scene, 505]))
    ood = seed in OOD
    width, dock_x, dock_y, noise = 2.45, 4.2, 0., 1.
    rail, entry_lo, entry_hi, entry, depart, speed, exit_y = (0.,) * 7
    if scene == 0:
        width += rng.uniform(-.21, .16) if ood else 0.
        bend = rng.uniform(-.14, .14) if ood else 0.
        half = width / 2
        walls = [(-7, sign * half, 0, sign * half + bend) for sign in (-1, 1)]
        walls += [(0, sign * half + bend, 7, sign * half) for sign in (-1, 1)]
        agents = [(-5.15, 0, 0, 5.8, 0, seed % 3), (5.15, 0, np.pi, -5.8, 0, (seed // 2) % 3)]
        steps = 144
    elif scene == 1:
        a, b, c, d = np.array([1.53, 1.84, 1.53, 1.84]) + (rng.uniform(-.14, .14, 4) if ood else np.zeros(4))
        walls = [(-8, -a, -b, -a), (-b, -a, -b, -8), (-8, c, -b, c), (-b, c, -b, 8),
                 (d, -a, 8, -a), (d, -8, d, -a), (d, c, 8, c), (d, c, d, 8)]
        rail = rng.uniform(-.13, .13) if ood else .02
        entry_lo, entry_hi, exit_y = -7.5, -6.25, 7.85
        entry = rng.uniform(-7.20, -6.45)
        depart = rng.uniform(.10, 1.10) if ood else rng.uniform(.36, .85)
        speed = rng.uniform(.88, 1.15) if ood else rng.uniform(.94, 1.09)
        agents = [(-5.65, -.46, 0, 6.8, -.46, 0), (5.65, .54, np.pi, -6.8, .54, 1),
                  (-.98, 5.9, -np.pi/2, -.98, -6.75, 1), (1.12, -5.0, np.pi/2, 1.12, 6.75, 2)]
        steps = 176
    elif scene == 2:
        half = 6.5 + (rng.uniform(-.35, .32) if ood else 0.)
        walls = [(-half, -half, half, -half), (half, -half, half, half),
                 (half, half, -half, half), (-half, half, -half, -half)]
        rotation = rng.uniform(-.145, .145) if ood else 0.
        agents = []
        for j in range(6):
            angle = j*np.pi/3 + rotation + (rng.uniform(-.09, .09) if ood else 0.)
            distance = rng.uniform(4.66, 5.28)
            x, y = distance*np.cos(angle), distance*np.sin(angle)
            agents.append((x, y, angle + np.pi, -x, -y, (seed + j) % 3))
        steps = 168
    else:
        dock_x += rng.uniform(-.22, .19) if ood else 0.
        dock_y += rng.uniform(-.18, .18) if ood else 0.
        noise = rng.uniform(1.08, 1.46) if ood else 1.
        width = 1.43 + (rng.uniform(-.10, .09) if ood else 0.)
        x, y = dock_x, dock_y
        walls = [(-5.5, y-1.52, x-1.15, y-1.52), (x-1.15, y-1.52, x-1.15, y-width/2),
                 (x-1.15, y-width/2, x+.64, y-width/2), (x+.64, y-width/2, x+.64, y+width/2),
                 (x+.64, y+width/2, x-1.08, y+width/2), (x-1.08, y+width/2, x-1.08, y+3.4),
                 (-5.5, y+1.36, x-2.76, y+1.36), (x-2.76, y+1.36, x-2.76, y+3.4)]
        agents = [(-.35, y, 0, x, y, seed % 3), (-2.08, y, 0, x, y, (seed+1) % 3),
                  (-3.86, y, 0, x, y, (seed+2) % 3)]
        steps = 408
    agents = np.array(agents, dtype=float)
    perturb = (.13, .084, .10) if ood else (.042, .031, .045)
    agents[:, :3] += rng.uniform(-1., 1., (len(agents), 3)) * perturb
    if scene == 1:
        # Keep Heavy/Medium/Light approaches strictly outside the terminal lane tube at release.
        agents[2, 0] = min(agents[2, 0], rail-.86)
        agents[3, 0] = max(agents[3, 0], rail+.73)
    draws = rng.random((len(agents), 3, 5))
    draws[:, :, :3] = rng.normal(size=(len(agents), 3, 3))
    if scene == 3:
        draws[seed % len(agents), 0, 3] = .015
    packed = np.r_[scene, len(agents), steps, len(walls), width, dock_x, dock_y, noise,
                   rail, entry_lo, entry_hi, entry, depart, speed, exit_y, agents.ravel(), np.ravel(walls), draws.ravel()]
    return packed, len(agents), steps


class Encoder(nn.Module):
    def __init__(self, outputs, barrier):
        super().__init__()
        self.edge = nn.Linear(EDGE, HIDDEN)
        self.gate = nn.Linear(HIDDEN, 1)
        self.mix = nn.Linear(HIDDEN + EGO, HIDDEN)
        self.out = nn.Linear(HIDDEN, outputs)
        self.barrier = barrier

    def forward(self, ego, edges):
        message = self.edge(edges).tanh()
        taper = (1 - edges[..., 9:10].square()).clamp(min=0).square()
        gate = self.gate(message).sigmoid() * taper * (edges[..., 4:5] > 0)
        pool = (gate*message).sum(1) / (1 + gate.sum(1))
        if self.barrier:
            ego = ego * ego.new_tensor([1, 1, 1, 0, 0, 1, 1, 1])
        return self.out(self.mix(torch.cat((pool, ego), 1)).tanh())

    def packed(self):
        layers = (self.edge, self.gate, self.mix, self.out)
        return np.concatenate([np.c_[layer.weight.detach().numpy(), layer.bias.detach().numpy()].ravel()
                               for layer in layers])


def limits(ego):
    v, brake, _, _, _, vmax, yawmax, reverse = ego.T
    accel = torch.where(brake < .75, .38, torch.where(brake < 1., .56, .76))
    lo = v - torch.where(v > 0, brake, accel) * .25
    hi = v + torch.where(v < 0, brake, accel) * .25
    lo = torch.where((v > 0) & (lo < 0), (v-accel*.25).clamp(max=0), lo)
    hi = torch.where((v < 0) & (hi > 0), (v+accel*.25).clamp(min=0), hi)
    return torch.stack((torch.maximum(-reverse, lo), -yawmax), 1), torch.stack((torch.minimum(vmax, hi), yawmax), 1)


def bounded(u, lo, hi):
    return torch.maximum(lo, torch.minimum(hi, u))


def advance_graph(ego, edges, u):
    """One held-edge derivative stencil with exact ego integration."""
    yaw = u[:, 1]*.25
    z = .5*yaw
    sinc = torch.sinc(z/torch.pi)
    # Fifth-order moment on |z| <= .204. The next omitted term is below 1e-8.
    moment = z*(1/3 - z.square()/30 + z.pow(4)/840)
    forward = .125*(ego[:, 0]+u[:, 0])*sinc
    lateral = .125*(u[:, 0]-ego[:, 0])*moment
    dx = forward*z.cos() - lateral*z.sin()
    dy = forward*z.sin() + lateral*z.cos()
    x = edges[..., 0]*5.8 + edges[..., 2]*.5 - dx[:, None]
    y = edges[..., 1]*5.8 + edges[..., 3]*.5 - dy[:, None]
    c, s = yaw.cos()[:, None], yaw.sin()[:, None]
    speed_x, speed_y = edges[..., 2], edges[..., 3]
    future = torch.stack(((c*x+s*y)/5.8, (-s*x+c*y)/5.8, c*speed_x+s*speed_y, -s*speed_x+c*speed_y,
                          *edges[..., 4:9].unbind(-1), (x.square()+y.square()+1e-12).sqrt()/5.8), -1)
    return torch.cat((u[:, :1], ego[:, 1:]), 1), future


@torch.no_grad()
def guide(barrier, ego, edges, lo, hi):
    nominal = ego[:, 3:5]
    anchor = bounded(nominal, lo, hi)
    h = barrier(ego, edges).squeeze(1)
    f = barrier(*advance_graph(ego, edges, anchor)).squeeze(1)
    columns = []
    for j in range(2):
        delta = torch.zeros_like(anchor)
        delta[:, j] = .005
        plus = barrier(*advance_graph(ego, edges, anchor+delta)).squeeze(1)
        minus = barrier(*advance_graph(ego, edges, anchor-delta)).squeeze(1)
        columns.append((plus-minus)/.01)
    normal = torch.stack(columns, 1)
    rhs = .75*h+.25*.025-f+(normal*anchor).sum(1)
    # Box-constrained QP with one squared nonnegative slack. Its KKT scalar
    # root satisfies lambda = rho*max(0, rhs - normal @ clipped_action).
    low = torch.zeros_like(rhs)
    high = 120*(rhs - (normal*torch.where(normal > 0, lo, hi)).sum(1)).clamp(min=0)
    for _ in range(20):
        mid = (low+high)*.5
        trial = bounded(nominal+mid[:, None]*normal, lo, hi)
        below = mid < 120*(rhs-(normal*trial).sum(1))
        low, high = torch.where(below, mid, low), torch.where(below, high, mid)
    target = bounded(nominal+(.5*(low+high))[:, None]*normal, lo, hi)
    return target, (rhs-(normal*target).sum(1)).clamp(min=0)


def freeze(barrier, policy):
    return np.r_[barrier.packed(), policy.packed()].astype(np.float64)


def trace_labels(lib, configurations, weights):
    positives, negatives = [], []
    for params, n, steps in configurations.values():
        trace = np.zeros((steps, n, GRAPH))
        metrics = np.empty(len(METRICS))
        lib.policy_trace(pointer(params), pointer(weights), pointer(metrics), pointer(trace))
        row = dict(zip(METRICS, metrics, strict=True))
        count = int(row['ticks'])
        # Each positive has eight more safe execution ticks. The last tick of
        # a terminated run is excluded from positive windows. Only witnessed
        # participants get a negative on the contact tick.
        stop = count - 8 - int(bool(row['contacts'] or row['unresolved']))
        good = trace[:max(0, stop):4].reshape(-1, GRAPH)
        positives.extend(good[good[:, 2] > 0])
        if row['contacts']:
            for key in ('first_a', 'first_b'):
                i = int(row[key])
                if 0 <= i < n and trace[count-1, i, 2] > 0:
                    negatives.append(trace[count-1, i].copy())
    return np.asarray(positives), np.asarray(negatives)


def train(lib, configurations):
    torch.set_num_threads(1)
    torch.manual_seed(50521)
    rng = np.random.default_rng(50521)
    batches = []
    for (seed, _), (params, _, _) in configurations.items():
        assert seed in DEV
        x = rng.random((192, 26))
        y = np.empty((len(x), GRAPH+4))
        lib.samples(pointer(params), len(x), pointer(x), pointer(y))
        batches.append(y)
    data = np.concatenate(batches)
    def tensors(examples):
        ego = torch.from_numpy(examples[:, :EGO].astype(np.float32))
        edges = torch.from_numpy(examples[:, EGO:GRAPH].astype(np.float32).reshape(-1, MAX_EDGES, EDGE))
        return ego, edges

    ego, edges = tensors(data)
    sign = data[:, GRAPH]
    safe, unsafe = [np.flatnonzero(data[:, GRAPH] == s) for s in (1, -1)]
    barrier, policy = Encoder(1, True), Encoder(2, False)
    teacher = Encoder(1, True)
    optim = torch.optim.Adam([*barrier.parameters(), *policy.parameters()], lr=.003)
    logs, online_counts = [], []
    for phase in range(6):
        teacher.load_state_dict(barrier.state_dict())
        positives, negatives = trace_labels(lib, configurations, freeze(barrier, policy))
        online_counts.append([len(positives), len(negatives)])
        totals = []
        for _ in range(72):
            n_pos, n_neg = (12 if len(positives) else 0), (6 if len(negatives) else 0)
            safe_examples = data[rng.choice(safe, 48-n_pos), :GRAPH]
            unsafe_examples = data[rng.choice(unsafe, 48-n_neg), :GRAPH]
            if n_pos:
                safe_examples = np.r_[safe_examples, positives[rng.choice(len(positives), n_pos)]]
            if n_neg:
                unsafe_examples = np.r_[unsafe_examples, negatives[rng.choice(len(negatives), n_neg)]]
            e, z = tensors(np.r_[safe_examples, unsafe_examples])
            lo, hi = limits(e)
            target, slack = guide(teacher, e, z, lo, hi)
            u = bounded(e[:, 3:5] + policy(e, z).tanh()*e.new_tensor([.80, 1.10]), lo, hi)
            h = barrier(e, z).squeeze(1)
            hn = barrier(*advance_graph(e, z, u)).squeeze(1)
            label_loss = torch.cat((.025-h[:48], .025+h[48:])).relu().mean()
            derivative = (.025-(hn-h)/.25-h).relu().mean()
            control = torch.linalg.vector_norm(u-target, dim=1).mean()
            loss = label_loss + .12*derivative + 1.15*control
            optim.zero_grad()
            loss.backward()
            optim.step()
            totals.append((label_loss.item(), derivative.item(), control.item(), slack.mean().item()))
        logs.append(np.mean(totals, axis=0).tolist())
    weights = freeze(barrier, policy)
    with torch.no_grad():
        h = barrier(ego, edges).squeeze(1).numpy()
        perm = rng.permutation(MAX_EDGES)
        assert torch.max((barrier(ego[:16], edges[:16])-barrier(ego[:16], edges[:16, perm])).abs()).item() < 1e-6
        assert torch.max((policy(ego[:16], edges[:16])-policy(ego[:16], edges[:16, perm])).abs()).item() < 1e-6
        for i in np.linspace(0, len(data)-1, 32, dtype=int):
            expected = np.r_[h[i], data[i, 3:5] + np.array([.80, 1.10]) * policy(ego[i:i+1], edges[i:i+1]).tanh().numpy()[0]]
            result = np.empty(3)
            lib.model_output(pointer(np.ascontiguousarray(data[i, :GRAPH])), pointer(weights), pointer(result))
            np.testing.assert_allclose(result, expected, atol=2e-6, rtol=0.)
    positive_now_unsafe = (sign<0) & (data[:, GRAPH+1]>0)
    swept_negative = positive_now_unsafe & (data[:, GRAPH+2]<=0)
    return weights, {'seed': 50521, 'sample_seeds': list(DEV), 'samples': len(data), 'safe_labels': len(safe),
                     'unsafe_labels': len(unsafe), 'precontact_unsafe': int(positive_now_unsafe.sum()),
                     'precontact_failed_swept_rollout': int(swept_negative.sum()),
                     'precontact_physical_wall_or_pair_witness': int((positive_now_unsafe & (data[:, GRAPH+3]>0)).sum()),
                     'online_label_counts_by_phase_safe_contact': online_counts,
                     'safe_sign_accuracy_DEV': float((h[safe] >= 0).mean()),
                     'unsafe_sign_accuracy_DEV': float((h[unsafe] < 0).mean()),
                     'loss_columns': ['label_margin', 'barrier_derivative_hinge', 'QP_policy_norm', 'QP_slack'],
                     'phase_mean_losses': logs, 'attention_permutation_check': True, 'native_inference_parity': True,
                     'weights_sha256': hashlib.sha256(weights.tobytes()).hexdigest(), 'weights': weights.tolist()}


def load_library(path):
    lib = ct.CDLL(str(path))
    lib.run_episode.argtypes = (PTR, ct.c_int, ct.c_int, PTR, PTR, PTR)
    lib.samples.argtypes = (PTR, ct.c_int, PTR, PTR)
    lib.model_output.argtypes = (PTR, PTR, PTR)
    lib.policy_trace.argtypes = (PTR, PTR, PTR, PTR)
    lib.check_start.argtypes = (PTR,)
    lib.check_start.restype = ct.c_int
    lib.run_episode.restype = lib.samples.restype = lib.model_output.restype = lib.policy_trace.restype = None
    lib.check_kernel.restype = ct.c_int
    return lib


def episode(lib, config, seed, scene, ctrl, fault, weights, timing=False):
    params, n, steps = config
    metrics = np.empty(len(METRICS))
    clocks = np.empty(steps) if timing else None
    lib.run_episode(pointer(params), ctrl, fault, pointer(weights), pointer(metrics), pointer(clocks) if timing else None)
    row = {key: (None if value >= 1e8 else int(value) if ix >= 13 else float(value))
           for ix, (key, value) in enumerate(zip(METRICS, metrics, strict=True))}
    row.update(seed=seed, scene=scene, method=ctrl, fault=fault, n=n)
    row['swept_clearance_mm'] = 1000*min(row[key] for key in METRICS[:3] if row[key] is not None)
    row['contact_or_unresolved'] = int(bool(row['contacts'] or row['unresolved']))
    row['completion_pct'] = 100*row['completed']/n
    row['unfinished_vehicle_s'] = n*(steps*.25)-row['completed']*(steps*.25)+row['completion_sum_s']
    return row, clocks[:row['ticks']] if timing else None


def exact_wilcoxon(d):
    """Conditional two-sided signed-rank permutation test, including tied ranks."""
    x = np.round(d[np.abs(d) > 1e-10], decimals=10)
    if not len(x):
        return 1., 0, 0.
    ranks = (2*rankdata(abs(x))).astype(int)
    observed = abs(np.dot(np.sign(x), ranks))
    masks = ((np.arange(1 << len(x))[:, None] >> np.arange(len(x))) & 1)*2-1
    return float(np.mean(abs(masks@ranks) >= observed)), len(x), float(min(ranks[x > 0].sum(), ranks[x < 0].sum())/2)


def holm(rows):
    previous = 0.
    for k, row in enumerate(sorted(rows, key=lambda r: r['p_exact'])):
        previous = max(previous, min(1., (len(rows)-k)*row['p_exact']))
        row['p_holm'] = previous


def paired(episodes):
    nominal = {(r['seed'], r['scene'], r['method']): r for r in episodes if r['fault'] == 0 and r['seed'] in OOD}
    stress = {(r['seed'], r['method'], r['fault']): r for r in episodes if r['fault']}
    draws = np.random.default_rng(50522).integers(0, 10, (20000, 10))
    pairs = [(5, 3), (6, 4), (7, 1), (7, 2), (9, 8), (5, 2), (5, 1), (6, 5), (6, 1), (8, 1)]
    fields = ['contact_or_unresolved', 'swept_clearance_mm', 'completion_pct', 'stall_vehicle_s', 'livelock_vehicle_s',
              'mutual_stop_s', 'unfinished_vehicle_s']
    rows = []

    def record(metric, family, a, b, data, fault=0):
        delta = np.array(data)
        ci = np.quantile(delta[draws].mean(axis=1), [.025, .975]).tolist()
        p, n, stat = exact_wilcoxon(delta)
        rows.append(dict(metric=metric, family=family, a=a, b=b, fault=fault, delta=float(delta.mean()),
                         ci95=ci, p_exact=p, nonzero_pairs=n, signed_rank_stat=stat, seed_differences=delta.tolist()))

    for metric in fields:
        start = len(rows)
        for a, b in pairs:
            record(metric, 'OOD nominal', a, b, [np.mean([nominal[s, j, a][metric]-nominal[s, j, b][metric]
                                                          for j in range(4)]) for s in OOD])
        holm(rows[start:])
        start = len(rows)
        for ctrl in FORMAL:
            for fault in (1, 2, 3):
                record(metric, 'OOD stress', ctrl, ctrl, [stress[s, ctrl, fault][metric]-nominal[s, 1, ctrl][metric]
                                                          for s in OOD], fault)
        holm(rows[start:])
    return rows


def run():
    start = perf_counter()
    compiler = subprocess.check_output(['g++', '--version'], text=True).splitlines()[0]
    with TemporaryDirectory(prefix='_p05_build_', dir=ROOT) as directory:
        build_path = Path(directory)
        # Put compiler intermediates in the same Windows sandbox as the DLL.
        env = os.environ | {'TMP': '.', 'TEMP': '.', 'TMPDIR': '.'}
        subprocess.run(['g++', '-std=c++17', '-O3', '-pipe', '-DNDEBUG', '-c', '../control_kernel_v6.cpp',
                        '-o', 'p05.o'], check=True, cwd=build_path, env=env)
        subprocess.run(['g++', '-shared', '-static', '-static-libgcc', '-static-libstdc++', 'p05.o', '-o', 'p05.dll'],
                       check=True, cwd=build_path, env=env)
        lib = load_library(build_path/'p05.dll')
        try:
            check = lib.check_kernel()
            assert check == 0, f'native geometry/reach/terminal self-check {check}'
            dev = {(s, j): world(s, j) for s in DEV for j in range(4)}
            assert all(lib.check_start(pointer(cfg[0])) for cfg in dev.values()), 'DEV start preflight'
            weights, training = train(lib, dev)
            print(f'Frozen DEV model at {perf_counter()-start:.1f} s', flush=True)
            ood = {(s, j): world(s, j) for s in OOD for j in range(4)}
            assert all(lib.check_start(pointer(cfg[0])) for cfg in ood.values()), 'OOD start preflight'
            rows = []
            timing = {(c, j): [] for c in range(len(CONTROLLERS)) for j in range(4)}
            for (seed, scene), config in (dev | ood).items():
                for ctrl in range(len(CONTROLLERS)):
                    row, tick = episode(lib, config, seed, scene, ctrl, 0, weights, seed in OOD)
                    rows.append(row)
                    if tick is not None:
                        timing[ctrl, scene].append(tick)
            print(f'Finished nominal panel at {perf_counter()-start:.1f} s', flush=True)
            for seed in OOD:
                for fault in (1, 2, 3):
                    for ctrl in range(len(CONTROLLERS)):
                        row, _ = episode(lib, ood[seed, 1], seed, 1, ctrl, fault, weights)
                        rows.append(row)
        finally:
            # ctypes does not unload a Windows DLL on object destruction.
            import _ctypes
            _ctypes.FreeLibrary(lib._handle)
    violations = [r for r in rows if r['fault'] == 0 and r['method'] in FORMAL and (
        not r['initial_feasible'] or r['contact_or_unresolved'] or r['retention_fail'] or r['belief_miss_checks']
        or r['accepted_certificates'] != r['ticks'])]
    def latency_summary(parts):
        ticks = np.concatenate(parts)
        return {'ticks': len(ticks), 'p95_ms': float(np.quantile(ticks, .95)), 'median_ms': float(np.median(ticks))}

    latency = {}
    for ctrl in range(len(CONTROLLERS)):
        latency[str(ctrl)] = latency_summary([part for j in range(4) for part in timing[ctrl, j]])
        latency[str(ctrl)]['by_scene'] = {str(j): latency_summary(timing[ctrl, j]) for j in range(4)}
    assert exact_wilcoxon(np.r_[np.ones(10)])[0] == 2/1024
    assert exact_wilcoxon(np.array([1., -1., 0.])) == (1., 2, 1.5)
    result = dict(stage='V6_S6_P05_L2_OCCLUSION_VIABILITY_CONTROL', package='C3', scenes=SCENES, controllers=CONTROLLERS,
                  faults=FAULTS, dev=list(DEV), ood=list(OOD), geometry_encoding='Native load() ABI with per-attempt draws',
                  configuration_vectors={f'{s}/{j}': cfg[0].tolist() for (s, j), cfg in (dev | ood).items()},
                  training=training, episodes=rows, statistics=paired(rows), latency=latency,
                  version={'python': platform.python_version(), 'compiler': compiler, 'numpy': np.__version__,
                           'torch': torch.__version__}, kernel_self_check=check,
                  nominal_formal_proof_protocol_violations=violations)
    result['deterministic_sha256'] = hashlib.sha256(json.dumps({k: result[k] for k in
        ('training', 'episodes', 'statistics', 'configuration_vectors')}, sort_keys=True, allow_nan=False).encode()).hexdigest()
    result['runtime_s'] = perf_counter()-start
    (ROOT/'result.json').write_text(json.dumps(result, indent=2, allow_nan=False)+'\n', encoding='utf-8')
    print(f"{len(rows)} episodes in {perf_counter()-start:.2f} s; nominal formal violations={len(violations)}; "
          f"deterministic SHA-256={result['deterministic_sha256']}", flush=True)
    if violations:
        raise RuntimeError('Nominal certificate or independent audit failed; see result.json.')
    if perf_counter()-start > 180:
        raise RuntimeError('The synchronous study exceeded 180 seconds.')


if __name__ == '__main__':
    run()
