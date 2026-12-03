"""DEV-only calibration, supervised imitation and multi-step policy learning."""

import numpy as np
from scipy.special import softmax

from traffic_model import FEATURES, TrafficSimulator

LEARN_HORIZON = 10800
SCALES = (('Workshop-B', 25), ('Workshop-B', 50), ('Workshop-F', 50), ('Workshop-F', 100))
DEV = tuple(range(2001, 2011))
OOD = tuple(range(3001, 3011))


def guarded_score(data):
    road, live = data['traffic'], data['liveness']
    return (0.16 * road['productive_main_corridor_crossings'] + road['transports_delivered']
            + 0.5 * data['system_kpis']['completed_wagons'] - 0.0015 * road['telemetry'].get('ready_seconds', 0)
            - 0.5 * live['escape_successes'])


def trial(spec):
    split, workshop, n, seed, regime, variant, arm, horizon, weights, mode, rng_seed = spec
    if split not in {'DEV', 'OOD'} or seed not in (DEV if split == 'DEV' else OOD):
        raise ValueError('Seed partition violation')
    if (mode or weights is not None) and split == 'OOD' and mode:
        raise ValueError('OOD cases cannot record training trajectories or labels')
    if split == 'DEV' and variant:
        raise ValueError('Capacity perturbations are held out from DEV')
    sim = TrafficSimulator(workshop, n, seed, regime, variant, arm, weights,
                           train=mode == 'rl', rng_seed=rng_seed, horizon=horizon,
                           oracle_examples=mode == 'imitation')
    d = sim.run()
    key = {'split': split, 'workshop': workshop, 'n': n, 'seed': seed, 'regime': regime,
           'capacity_variant': variant, 'arm': arm, 'horizon_s': horizon}
    if mode == 'cma':
        return guarded_score(d)
    if mode == 'rl':
        return sim.trajectory, guarded_score(d)
    return ({**key, **{field: d[field] for field in ('classes', 'safety', 'liveness', 'system_kpis',
                                                       'traffic', 'trace_sha256')}}, sim.examples)


def spec(split, scale, seed, arm, *, regime='coupled', variant=0, horizon=86400,
         weights=None, mode='', rng_seed=0):
    return split, *scale, seed, regime, variant, arm, horizon, weights, mode, rng_seed


def optimize_cma(pool, updates=6):
    rng = np.random.default_rng(40607)
    dim, population, parents = 7, 9, 4
    rank_weights = np.log(parents + 0.5) - np.log(np.arange(1, parents + 1))
    rank_weights /= rank_weights.sum()
    mu_eff = 1 / (rank_weights @ rank_weights)
    c_sigma = (mu_eff + 2) / (dim + mu_eff + 5)
    d_sigma = 1 + 2 * max(0, np.sqrt((mu_eff - 1) / (dim + 1)) - 1) + c_sigma
    c_c = (4 + mu_eff / dim) / (dim + 4 + 2 * mu_eff / dim)
    c1 = 2 / ((dim + 1.3) ** 2 + mu_eff)
    c_mu = min(1 - c1, 2 * (mu_eff - 2 + 1 / mu_eff) / ((dim + 2) ** 2 + mu_eff))
    expected_norm = np.sqrt(dim) * (1 - 1 / (4 * dim) + 1 / (21 * dim ** 2))
    mean, p_sigma, p_c = np.zeros((3, dim))
    covariance, sigma = np.eye(dim), 0.65
    best, best_score = mean.copy(), -np.inf
    history = []
    cases = [(SCALES[(seed - DEV[0] + shift) % 4], seed) for shift in (0, 2) for seed in DEV]
    for gen in range(updates):
        eig, basis = np.linalg.eigh(covariance)
        transform = (basis * np.sqrt(eig)) @ basis.T
        inverse = (basis / np.sqrt(eig)) @ basis.T
        directions = rng.standard_normal((population, dim)) @ transform
        directions[0] = (best - mean) / sigma
        proposals = mean + sigma * directions
        # Each generation uses the same ten seed clusters and same four-scale balance.
        jobs = [spec('DEV', scale, seed, 'CMAES_OnlineGuidance', weights=theta,
                     horizon=LEARN_HORIZON, mode='cma') for theta in proposals for scale, seed in cases[:10]]
        scores = np.asarray(list(pool.map(trial, jobs, chunksize=1))).reshape(population, -1).mean(axis=1)
        order = np.argsort(-scores, kind='stable')
        if scores[order[0]] > best_score:
            best, best_score = proposals[order[0]].copy(), float(scores[order[0]])
        selected = directions[order[:parents]]
        displacement = rank_weights @ selected
        p_sigma = (1 - c_sigma) * p_sigma + np.sqrt(c_sigma * (2 - c_sigma) * mu_eff) * (inverse @ displacement)
        norm = np.linalg.norm(p_sigma)
        h_sigma = norm / np.sqrt(1 - (1 - c_sigma) ** (2 * (gen + 1))) < (1.4 + 2 / (dim + 1)) * expected_norm
        p_c = (1 - c_c) * p_c + h_sigma * np.sqrt(c_c * (2 - c_c) * mu_eff) * displacement
        covariance = ((1 - c1 - c_mu + (not h_sigma) * c1 * c_c * (2 - c_c)) * covariance
                      + c1 * np.outer(p_c, p_c) + c_mu * (selected.T * rank_weights) @ selected)
        mean += sigma * displacement
        sigma *= np.exp(c_sigma / d_sigma * (norm / expected_norm - 1))
        history.append({'generation': gen + 1, 'scores': scores.tolist(), 'best_score': best_score,
                        'sigma': float(sigma)})
        print(f'CMA-ES {gen + 1}/{updates}, best {best_score:.3f}', flush=True)
    return best, {'population': population, 'cases_per_candidate': len(cases[:10]),
                  'episodes': updates * population * len(cases[:10]), 'case_list': cases[:10], 'history': history}


def logits(matrix, endpoints, weights):
    field = matrix @ weights
    gates = np.column_stack((np.zeros(len(endpoints)), field[endpoints, 0]))
    return np.vstack((gates, np.r_[0., field[:, 1:].mean(axis=0)]))


def score_gradient(matrix, endpoints, residual):
    gradient = np.zeros((FEATURES, 3))
    gradient[:, 0] = matrix[endpoints].reshape(-1, FEATURES).T @ residual[:-1, 1:].reshape(-1)
    gradient[:, 1:] = np.outer(matrix.mean(axis=0), residual[-1, 1:])
    return gradient / len(residual)


def imitation(examples):
    # Exact same function class as RL. Oracle trigger-only labels, no OOD model selection.
    weights = np.zeros((FEATURES, 3))
    weights[0] = -0.5
    histogram = np.zeros(3, dtype=int)
    priority_histogram = histogram.copy()
    gate_histogram = histogram.copy()
    for _, _, choice in examples:
        gate_histogram += np.bincount(choice[:-1], minlength=3)
        priority_histogram[choice[-1]] += 1
    if not examples:
        raise AssertionError('No DEV teacher decisions')
    for _ in range(65):
        grad = np.zeros_like(weights)
        for matrix, endpoints, choice in examples:
            residual = -softmax(logits(matrix, endpoints, weights), axis=1)
            residual[np.arange(len(choice)), choice] += 1
            grad += score_gradient(matrix, endpoints, residual)
        weights += 0.35 * (grad / len(examples) - 0.002 * weights)
    return weights, {'examples': len(examples), 'gate_label_counts': gate_histogram.tolist(),
                     'priority_label_counts': priority_histogram.tolist(), 'iterations': 65}


def rl_train(pool, updates=9):
    weights = np.zeros((FEATURES, 3))
    weights[0] = -0.55
    first = np.zeros_like(weights)
    second = first.copy()
    history = []
    gamma = 0.94
    # One actor, two independently sampled rollouts per DEV seed per update.
    for update in range(updates):
        jobs = [spec('DEV', SCALES[(i + 2 * repeat + update) % len(SCALES)], seed, 'SharedField_RL03',
                     weights=weights, horizon=LEARN_HORIZON, mode='rl',
                     rng_seed=500000 + update * 200 + repeat * 20 + i)
                for repeat in range(2) for i, seed in enumerate(DEV)]
        episodes = list(pool.map(trial, jobs, chunksize=1))
        states, returns, rows, episode_ids = [], [], [], []
        for i, (trajectory, _) in enumerate(episodes):
            discounted = 0.
            for matrix, endpoints, choice, reward in reversed(trajectory):
                discounted = reward + gamma * discounted
                states.append(matrix.mean(axis=0))
                returns.append(discounted)
                rows.append((matrix, endpoints, choice))
                episode_ids.append(i)
        x, y = np.asarray(states), np.asarray(returns)
        episode_ids = np.asarray(episode_ids)
        advantages = np.empty_like(y)
        # Cross-fit the state-only ridge baseline across disjoint rollout indices.
        for fold in (0, 1):
            train = episode_ids % 2 != fold
            test = ~train
            beta = np.linalg.solve(x[train].T @ x[train] + 0.5 * np.eye(FEATURES), x[train].T @ y[train])
            advantages[test] = y[test] - x[test] @ beta
        advantages = np.clip(advantages / max(advantages.std(), 1e-6), -4, 4)
        grad = np.zeros_like(weights)
        for (matrix, endpoints, choice), advantage in zip(rows, advantages):
            prob = softmax(logits(matrix, endpoints, weights), axis=1)
            logp = np.log(np.maximum(prob, 1e-12))
            entropy_derivative = -prob * (logp - (logp * prob).sum(axis=1, keepdims=True))
            residual = -prob.copy()
            residual[np.arange(len(choice)), choice] += 1
            grad += score_gradient(matrix, endpoints, advantage * residual + 0.025 * entropy_derivative)
        grad /= len(rows)
        first = 0.9 * first + 0.1 * grad
        second = 0.999 * second + 0.001 * grad ** 2
        weights += 0.085 * (first / (1 - 0.9 ** (update + 1))) / (
            np.sqrt(second / (1 - 0.999 ** (update + 1))) + 1e-8)
        history.append({'update': update + 1, 'epochs': len(rows), 'gradient_norm': float(np.linalg.norm(grad)),
                        'mean_rollout_objective': float(np.mean([score for _, score in episodes]))})
        print(f'RL03 {update + 1}/{updates}, {len(rows)} epochs, reward {history[-1]["mean_rollout_objective"]:.3f}',
              flush=True)
    return weights, {'discount': gamma, 'epochs_per_episode': LEARN_HORIZON // 60,
                     'episodes': updates * 2 * len(DEV), 'optimizer': 'Adam', 'history': history,
                     'deployment_rule': 'final actor, deterministic argmax'}
