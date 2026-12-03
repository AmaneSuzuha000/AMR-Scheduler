"""Four return-ready branches, synchronization gate, and nonpreemptive FIFO join queue."""
import numpy as np


class ForkJoinFourBranch:
    def __init__(self, release, due, branch_ids, servers, assembly_ticks=2):
        self.release = np.asarray(release, dtype=int)
        self.due = np.asarray(due, dtype=int)
        self.branches = np.asarray(branch_ids, dtype=int).reshape(-1, 4)
        self.servers = servers  # None is the unlimited-assembly small MILP case
        self.assembly_ticks = assembly_ticks

    def schedule(self, completion):
        returns = completion[self.branches]
        ready = np.all(np.isfinite(returns), axis=1)
        join = np.max(returns, axis=1)
        start = np.full(len(join), np.inf)
        if self.servers is None:
            start = join.copy()
        else:
            free = np.zeros(self.servers)
            for kit in np.flatnonzero(ready)[np.argsort(join[ready], kind='stable')]:
                i = np.argmin(free)
                free[i] = start[kit] = max(join[kit], free[i])
                free[i] += self.assembly_ticks
        assert np.all(start[ready] >= join[ready]) and not np.any(np.isfinite(start[~ready]))
        return returns, join, start, start + self.assembly_ticks

    def marginal(self, task_ids, kit_of, branch_of, projected_rows, duration):
        """Increased join ETA if one candidate branch is deferred for one quoted job."""
        delta = np.zeros_like(duration, dtype=float)
        cols = np.flatnonzero(kit_of[task_ids] >= 0)
        if len(cols):
            others = projected_rows[kit_of[task_ids[cols]]].copy()
            others[np.arange(len(cols)), branch_of[task_ids[cols]]] = -np.inf
            sibling = others.max(axis=1)
            own = duration[:, cols]
            delta[:, cols] = np.maximum(own + 3, sibling) - np.maximum(own, sibling)
        return delta


def jensen_audit(returns, release, start, cutoff, tick_s, seed):
    # Fixed cohort: every sibling arrived and assembly started by cutoff.
    eligible = start <= cutoff
    if not np.any(eligible):
        return {'n': 0}
    x = (returns[eligible] - release[eligible, None]) * tick_s
    mx, mn = x.max(axis=1), x.min(axis=1)
    means = x.mean(axis=0)
    variances = x.var(axis=0)
    start_rel = (start[eligible] - release[eligible]) * tick_s
    cov = (x - means).T @ (x - means) / len(x)
    denom = np.sqrt(variances[:, None] * variances)
    corr = np.divide(cov, denom, out=np.full_like(cov, np.nan), where=denom > 0)
    cross = corr[np.triu_indices(4, 1)]
    rng = np.random.default_rng([seed, 713])
    independent = np.stack([np.column_stack([rng.permutation(col) for col in x.T]) for _ in range(24)])
    comono = np.sort(x, axis=0)
    equal = x - means + means.max()
    gap = mx.mean() - means.max()
    sync, queue = (mx - mn).mean(), (start_rel - mx).mean()
    wait = (start_rel - mn).mean()
    assert gap >= -1e-8 and abs(wait - sync - queue) < 1e-7
    min_gap=means.min()-mn.mean()
    assert min_gap >= -1e-8 and abs(sync - np.ptp(means) - gap - min_gap)<1e-7
    # Common positive scaling holds means, standardized joint ranks and correlations fixed.
    half = means + .5*(x-means)
    return dict(n=len(x), wait_s=wait, synchronization_s=sync, assembly_queue_s=queue,
                join_s=mx.mean(), max_branch_mean_s=means.max(), jensen_gap_s=max(0., gap),
                lower_extremum_gap_s=max(0.,min_gap), mean_only_spread_s=np.ptp(means),
                half_dispersion_jensen_s=half.max(axis=1).mean()-means.max(),
                half_dispersion_sync_s=np.ptp(half,axis=1).mean(),
                branch_means_s=means.tolist(), branch_variances_s2=variances.tolist(),
                branch_covariances_s2=cov.tolist(),
                correlations=[[None if np.isnan(v) else float(v) for v in row] for row in corr],
                mean_offdiag_corr=float(np.nanmean(cross)) if np.any(np.isfinite(cross)) else None,
                independent_jensen_s=independent.max(axis=-1).mean() - means.max(),
                independent_sync_s=np.ptp(independent, axis=-1).mean(),
                comonotone_jensen_s=comono.max(axis=1).mean()-means.max(),
                comonotone_sync_s=np.ptp(comono, axis=1).mean(),
                equalized_branch_means_jensen_s=equal.max(axis=1).mean()-means.max())
