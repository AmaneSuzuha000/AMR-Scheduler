"""Exact finite-instance property tests; no episode seeds used."""
from collections import defaultdict
import numpy as np
from scipy.optimize import linear_sum_assignment


def solve(c):
    # Collapse corridor dimension only after adding prices; recover the chosen corridor.
    kk = c.argmin(axis=2)
    i, j = linear_sum_assignment(c.min(axis=2))
    return i, j, kk[i, j]


def shiftmarks(t, weight, z, soft, width=3, offsets=(0, 1)):
    # Large fixed guard space for all the test marks; no clipping in this function.
    out = np.zeros((4, len(offsets), 20))
    for a, o in enumerate(offsets):
        u = (t + o) / width
        k = np.floor(u).astype(int)
        f = u - k if soft else np.zeros_like(u)
        np.add.at(out[:, a], (z, k), weight * (1 - f))
        np.add.at(out[:, a], (z, k + 1), weight * f)
    return out


def trace(selected, eta, resource, drift, due, service):
    # Nonpreemptive per-resource nominal-ETA FIFO, with perturbed ready times.
    free = defaultdict(float)
    tard = 0.
    waits = []
    for i in sorted(range(len(eta)), key=lambda i: (eta[i], i)):
        r = resource[i]
        ready = eta[i] + drift[i]
        start = max(free[r], ready)
        free[r] = start + service
        waits.append(start - ready)
        tard += max(0., free[r] - due[selected[i]])
    return tard, max(waits)


def verify():
    rng = np.random.default_rng(90460)  # not an episode or workload seed
    ratio, violations, count = defaultdict(list), defaultdict(int), defaultdict(int)
    vacuous = defaultdict(int)
    chain_rows=[]

    def check(name, err, bound):
        count[name] += 1
        violations[name] += int(err > bound + 1e-8 or err < -1e-8 or not np.isfinite(err + bound))
        if bound > 1e-13:
            ratio[name].append(max(0., err) / bound)
        else:
            vacuous[name] += 1

    for rep in range(3600):
        group = ('random', 'boundary', 'coherent', 'near_tie', 'wide_shift', 'no_shift')[rep % 6]
        n = int(rng.integers(2, 7)); b = int(rng.integers(1, 13))
        beta = np.array([.25, .5, .75, 1.])[:, None, None]
        zone = rng.integers(0, 4, b); w = rng.uniform(.2, 1.5, b)
        t = rng.uniform(13., 39., b); delta = rng.uniform(-4, 4, b)
        if group == 'boundary':
            t = 18. - np.full(b, 1e-7); delta = np.full(b, 2e-7)
        if group == 'coherent':
            t[:] = 18.75; delta[:] = 2.5; zone[:] = 3
        if group == 'near_tie':
            t[:] = 18.75; delta[:] = .5; zone[:] = 3
        if group == 'wide_shift':
            delta[:] = 8.
        if group == 'no_shift':
            delta[:] = 0.
        eps = max(abs(delta)); right = t + delta
        q = np.sum([np.floor((t + o) / 3) != np.floor((right + o) / 3) for o in (0, 1)], axis=0)
        for soft in (False, True):
            a, d = (shiftmarks(x, w, zone, soft) for x in (t, right))
            dp = (d - a) * beta
            ob = 4 * sum(w * np.minimum(abs(delta) / 3, 1)) if soft else 2 * (w @ q)
            pb = max(np.bincount(zone, weights=w * beta[zone, 0, 0] * (np.minimum(abs(delta) / 3, 1) if soft else (q > 0)), minlength=4))
            tag = 'soft' if soft else 'hard'
            check(tag + '_occupancy_l1', abs(d - a).sum(), ob)
            check(tag + '_price_infty', abs(dp).max(), pb)
            check(tag + '_occupancy_l1/' + group, abs(d - a).sum(), ob)
        # Separately test the frozen integer keys after ceiling. Integer displacement can differ from delta.
        u, v = np.ceil(t), np.ceil(right)
        qint = np.sum([np.floor((u+o)/3) != np.floor((v+o)/3) for o in (0, 1)], axis=0)
        check('ceil_two_offset_crossings', int(qint.max()), 0 if eps == 0 else (1 if eps <= 1 else 2))
        a, d = (shiftmarks(x, w, zone, False) for x in (u, v))
        p0, p1 = (a * beta).ravel(), (d * beta).ravel()
        dp = p1 - p0; dpnorm = abs(dp).max()
        qbound = 0 if eps == 0 else (1 if eps <= 1 else 2)
        pb = max(np.bincount(zone, weights=w * beta[zone, 0, 0] * bool(qbound), minlength=4))
        check('ceil_hard_price_infty_epsilon_only', dpnorm, pb)
        shape = (n, n, 2)
        fp = rng.integers(0, p0.size, (*shape, 3)); mass = rng.uniform(.1, 1, fp.shape)
        base = rng.uniform(10, 30, shape)
        if group == 'near_tie':
            base = rng.uniform(20, 20.02, shape)
            nonzero = np.flatnonzero(dp)
            if len(nonzero):
                fp = rng.choice(nonzero, fp.shape)
        H0 = base + (p0[fp]*mass).sum(axis=-1)
        H1 = base + (p1[fp]*mass).sum(axis=-1)
        x, y = solve(H0), solve(H1)
        B = mass.sum(axis=-1).max(axis=(1, 2)).sum()
        gap = H0[y].sum() - H0[x].sum()
        scale = 2*B*dpnorm
        err = H1-H0
        # Exact oscillation on the feasible assignment domain uses two assignment oracles.
        osc = err[solve(-err)].sum() - err[solve(err)].sum()
        check('assignment_exact_oscillation', gap, osc)
        check('assignment_price_only', gap, scale)
        check('assignment_price_only/' + group, gap, scale)
        # Calibrated bridge in a finite-queue experiment, with nonidentical due times.
        # The price is not assumed to be a true delay: audit the residual explicitly.
        eta = 13 + base
        due = rng.uniform(25, 34, n)
        res = rng.integers(0, 3, shape)
        drift = rng.uniform(-eps, eps, n)
        f = .88
        Tx, wx = trace(x[1], eta[x], res[x], drift, due, f)
        Ty, wy = trace(y[1], eta[y], res[y], drift, due, f)
        wait = (n-1)*f + 2*eps
        check('finite_batch_queue_wait', max(wx,wy), wait)
        # U counts no-queue nominal tardiness including service. Bound its discrepancy
        # from a frozen linear oracle uniformly by row-wise residual oscillation.
        U = np.maximum(0, eta + f - due[None, :, None])
        slope = .6
        residual = U - slope * H0
        osc0 = (residual.max(axis=(1,2))-residual.min(axis=(1,2))).sum()
        delivery = max(0., Ty - Tx)
        check('actual_delivery_with_observed_price', delivery, slope*scale + osc0 + n*(wait+2*eps))
        check('actual_delivery_end_to_end_epsilon_only', delivery, slope*2*B*pb + osc0 + n*(wait+2*eps))
        total_bound=slope*2*B*pb + osc0 + n*(wait+2*eps)
        check('actual_delivery_end_to_end_epsilon_only/' + group, delivery, total_bound)
        chain_rows.append([group,float(eps),float(dpnorm),float(pb),float(gap),float(osc),float(scale),float(osc0),float(n*(wait+2*eps)),float(delivery),float(total_bound),float(delivery/total_bound)])

    # Sharp reassignment/tardiness witness: one row, two fixed options with distinct price keys.
    # Original congestion is on option 2; jitter moves one mark entirely to option 1.
    for k in range(1, 51):
        eta = 10. ** (-k/10)
        J = np.array([[[0.], [2.-eta]]]); E = np.array([[[1.], [-1.]]])
        x,y=solve(J),solve(J+E)
        gap = J[y].sum() - J[x].sum()
        def delivery(choice):
            ret,_=trace(choice[1],5+J[choice],np.array([0]),np.array([0.]),np.array([6.,6.]),1.)
            return ret
        actual=delivery(y)-delivery(x)
        assert abs(actual-gap)<1e-12
        check('sharp_assignment_and_calibrated_delivery', actual, 2.)
    assert not any(violations.values()), dict(violations)
    return {'instances': 3650, 'random_and_adversarial_chain_instances': 3600,
            'chain_columns':['group','epsilon','price_error','price_bound','assignment_gap','assignment_oscillation','assignment_price_bound','residual_bound','waiting_and_drift_bound','delivery_loss','delivery_bound','delivery_tightness'],
            'chain_rows':chain_rows,
            'checks': {k: {'n': count[k], 'violations': violations[k], 'zero_bound':vacuous[k],
                           'ratio_n':len(ratio[k]), 'ratio_mean':float(np.mean(ratio[k])) if ratio[k] else None,
                           'ratio_p95':float(np.quantile(ratio[k],.95)) if ratio[k] else None,
                           'ratio_max':max(ratio[k], default=None)} for k in count}}
