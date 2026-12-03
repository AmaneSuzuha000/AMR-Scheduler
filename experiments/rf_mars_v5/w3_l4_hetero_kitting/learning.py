"""DEV-only counterfactual regression and fitted multi-step afterstate TD."""
from collections import Counter
from dataclasses import dataclass
from math import exp

import numpy as np

from dispatch import EDGE_NAMES, GAMMA, GLOBAL_NAMES, SCALE

ROLLOUT_S = 3600
TD_STEPS = 8
TD_SECONDS = 2400


class CounterfactualCollector:
    def __init__(self, seed):
        self.rng = np.random.default_rng(seed)
        self.grid = iter(k * 3700 + int(self.rng.integers(0, 2600)) for k in range(18))
        self.next_s = next(self.grid, None)
        self.rows = []

    def __call__(self, sim, frame, chosen, score, road):
        if self.next_s is None or sim.now < self.next_s or sim.now + ROLLOUT_S > sim.config.horizon_s:
            return
        if len(set(frame.cc)) < 2:
            return
        chosen_set = set(chosen)
        options = [i for i, j in enumerate(frame.cc) if frame.jobs[j].wagon is not None]
        if not options:
            return
        # Alternate on-policy pairs and feasible off-policy challengers.
        blocked = [i for i in options if (i in chosen_set) == (len(self.rows) % 2 == 0)]
        pool = blocked or options
        i = pool[int(self.rng.integers(len(pool)))]
        col = frame.cc[i]
        job = frame.jobs[col]
        take = sim._match(frame, score, road, force=i)
        defer = sim._match(frame, score, road, forbid_job=col)
        cutoff = sim.now + ROLLOUT_S
        a, censored_a = sim.counterfactual(frame, take, job.wagon, cutoff)
        b, censored_b = sim.counterfactual(frame, defer, job.wagon, cutoff)
        self.rows.append({'x': frame.features[i].tolist(), 'gain_s': b - a, 'time_s': sim.now,
                          'job': job.id, 'wagon': job.wagon, 'phase': job.phase, 'component': job.component,
                          'force_agent': frame.agents[frame.rr[i]].id, 'on_policy': i in chosen_set,
                          'force_censored': censored_a, 'defer_censored': censored_b})
        self.next_s = next(self.grid, None)
        while self.next_s is not None and self.next_s <= sim.now:
            self.next_s = next(self.grid, None)


def _ridge(x, y, penalty):
    return np.linalg.solve(x.T @ x + np.diag(penalty), x.T @ y)


def fit_counterfactual(rows_by_case):
    x = np.array([r['x'] for case in rows_by_case for r in case['samples']])
    y = np.array([r['gain_s'] / 300 for case in rows_by_case for r in case['samples']])
    groups = np.array([case['seed'] for case in rows_by_case for _ in case['samples']])
    penalty = np.r_[1., np.full(x.shape[1] - 1, 14.)]
    cv, cv_reference = np.empty(len(y)), np.empty(len(y))
    for seed in sorted(set(groups)):
        train = groups != seed
        cv[~train] = x[~train] @ _ridge(x[train], y[train], penalty)
        cv_reference[~train] = y[train].mean()
    rows = [r for case in rows_by_case for r in case['samples']]
    return _ridge(x, y, penalty), {
        'n': len(y), 'units_per_label': 300, 'horizon_s': ROLLOUT_S,
        'observed_label_min_s': int(300 * y.min()), 'observed_label_max_s': int(300 * y.max()),
        'mean_label_s': float(300 * y.mean()), 'nonzero': int(np.count_nonzero(y)),
        'positive': int(np.sum(y > 0)), 'negative': int(np.sum(y < 0)),
        'force_censored': sum(r['force_censored'] for r in rows),
        'defer_censored': sum(r['defer_censored'] for r in rows),
        'both_censored': sum(r['force_censored'] and r['defer_censored'] for r in rows),
        'on_policy': sum(r['on_policy'] for r in rows),
        'phase_counts': dict(Counter(r['phase'] for r in rows)),
        'cv_mae_s': float(300 * np.mean(np.abs(cv - y))),
        'cv_constant_mae_s': float(300 * np.mean(np.abs(cv_reference - y))),
    }


class TDCollector:
    def __init__(self):
        self.rows = []
        self.fleet = None

    def __call__(self, sim, frame, chosen, score, road):
        self.fleet = len(sim.agents)
        road_load = np.asarray(frame.footprint[frame.groups[chosen]].sum(axis=0)).ravel()
        # The online matching's objective has a linear dispatch term and a quadratic road term.
        immediate = (score[chosen].sum() - 120 * (np.dot(frame.road_fixed, road_load)
                                                  + 0.5 * np.dot(road_load, road_load))) / (SCALE * self.fleet)
        phi = np.r_[sim.state_features(), frame.features[chosen].sum(axis=0) / self.fleet]
        self.rows.append((sim.now, phi, float(immediate), len(chosen)))

    def finish(self, sim):
        horizon = sim.config.horizon_s
        knots = np.asarray([r[0] for r in self.rows] + [horizon])
        dt = np.diff(knots)
        interval_reward = np.zeros(len(dt))
        # Exact overlap accounting within each decision interval in the executed trajectory.
        def exposure(start, stop):
            return np.maximum(0, np.minimum(knots[1:], stop) - np.maximum(knots[:-1], start)) / TD_SECONDS
        for w in sim.wagons.values():
            spec = w.spec
            joined = w.joined_s() if w.joined_s() is not None else horizon
            finished = w.completed_s if w.completed_s is not None else horizon
            first = min((b.returned_s for b in w.branches.values() if b.returned_s is not None), default=joined)
            interval_reward -= (0.32 * exposure(spec.release_s, joined) + 0.20 * exposure(first, joined)
                                + 0.40 * exposure(spec.release_s + 10800, finished)) / self.fleet
            if w.completed_s is not None:
                i = np.clip(np.searchsorted(knots, w.completed_s, side='left') - 1, 0, len(dt) - 1)
                interval_reward[i] += (0.18 + 0.30 * (w.completed_s - spec.release_s <= 10800)) / self.fleet
        return {'features': np.stack([r[1] for r in self.rows]),
                'immediate': np.asarray([r[2] for r in self.rows]), 'reward': interval_reward,
                'dt': dt, 'actions': sum(r[3] for r in self.rows)}


def fit_td(episodes, previous):
    xs, ys = [], []
    for episode in episodes:
        x, immediate, reward, dt = (episode[k] for k in ('features', 'immediate', 'reward', 'dt'))
        discount = np.exp(-dt / TD_SECONDS)
        target = np.zeros(len(x))
        for start in range(len(x)):
            stop = min(start + TD_STEPS, len(x))
            value = float(x[stop] @ previous) if stop < len(x) else 0.0
            for step in range(stop - 1, start - 1, -1):
                next_reward = immediate[step + 1] if step + 1 < len(x) else 0.0
                value = reward[step] + discount[step] * (next_reward + GAMMA * value)
            target[start] = value
        xs.append(x)
        ys.append(target)
    x, y = np.concatenate(xs), np.concatenate(ys)
    g, e = len(GLOBAL_NAMES), len(EDGE_NAMES)
    # Regularize action features against batch-level reward noise and damp target updates.
    penalty = np.r_[np.full(g, 30.), np.full(e, 120.)]
    fitted = _ridge(x, y, penalty)
    updated = 0.35 * previous + 0.65 * fitted
    return updated, {'episodes': len(episodes), 'transitions': len(y), 'actions': sum(x['actions'] for x in episodes),
                     'target_mean': float(y.mean()), 'target_sd': float(y.std()),
                     'td_target_rmse_before': float(np.sqrt(np.mean((x @ previous - y) ** 2))),
                     'td_target_rmse_after': float(np.sqrt(np.mean((x @ updated - y) ** 2))),
                     'action_weight_norm': float(np.linalg.norm(updated[g:])),
                     'mean_decision_interval_s': float(np.mean(np.concatenate([r['dt'] for r in episodes])))}
