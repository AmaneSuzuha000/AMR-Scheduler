"""Standalone L4 transport contract. Nodes are opaque integer labels within a backend."""

from dataclasses import dataclass
from typing import Protocol

import numpy as np
from scipy.sparse.csgraph import shortest_path


@dataclass(frozen=True)
class Agent:
    id: int
    speed: float = 1.0


class TransportOracle(Protocol):
    def T(self, agent: Agent, origin: int, dest: int, t: float) -> tuple[float, float, bool]:
        """Return duration in seconds, generalized cost, and reachability at departure t."""
        ...


class DeterministicShortestPathBackend:
    """Directed weighted graph. Missing arcs are represented by infinity."""

    def __init__(self, arc_seconds):
        arcs = np.asarray(arc_seconds, dtype=float)
        if arcs.ndim != 2 or arcs.shape[0] != arcs.shape[1] or not len(arcs):
            raise ValueError('Expected a nonempty square directed travel-time matrix')
        if np.isnan(arcs).any() or (arcs < 0).any():
            raise ValueError('Arc times must be nonnegative or infinity')
        self.distance, self.predecessor = shortest_path(
            np.ma.masked_where(~np.isfinite(arcs), arcs), directed=True,
            method='FW', return_predecessors=True,
        )

    def batch(self, speed, origin, dest, t):
        duration = self.distance[origin, dest] / speed
        return duration, duration, np.isfinite(duration)

    def T(self, agent, origin, dest, t):
        if not np.isfinite(agent.speed) or agent.speed <= 0:
            raise ValueError('Agent speed must be finite and positive')
        if min(origin, dest) < 0 or max(origin, dest) >= len(self.distance):
            raise IndexError('Unknown transport node')
        eta, cost, feasible = self.batch(agent.speed, origin, dest, t)
        return float(eta), float(cost), bool(feasible)

    def realized(self, speed, origin, dest, t, z_transit, z_dwell):
        return self.batch(speed, origin, dest, t)[0]

    def observe(self, load):
        """Optional fast-path hook for a transport-owned load snapshot."""


class StochasticTravelTimeBackend(DeterministicShortestPathBackend):
    """Quote conditional mean duration. Execution uses externally keyed normal draws."""

    def __init__(self, arc_seconds, transit_sigma=0.38, dwell_sigma=0.62, dwell_s=4.0):
        super().__init__(arc_seconds)
        if not np.isfinite([transit_sigma, dwell_sigma, dwell_s]).all() or min(transit_sigma, dwell_sigma, dwell_s) < 0:
            raise ValueError('Stochastic transport parameters must be finite and nonnegative')
        self.transit_sigma = transit_sigma
        self.dwell_sigma = dwell_sigma
        self.dwell_s = dwell_s

    def batch(self, speed, origin, dest, t):
        transit, _, feasible = super().batch(speed, origin, dest, t)
        eta = transit + self.dwell_s * (np.asarray(origin) != dest)
        return eta, eta, feasible

    def realized(self, speed, origin, dest, t, z_transit, z_dwell):
        transit, _, _ = super().batch(speed, origin, dest, t)
        st, sd = self.transit_sigma, self.dwell_sigma
        transit = transit * np.exp(st * z_transit - st**2 / 2)
        dwell = self.dwell_s * (np.asarray(origin) != dest) * np.exp(sd * z_dwell - sd**2 / 2)
        return transit + dwell


class TimeVaryingCongestionBackend(DeterministicShortestPathBackend):
    """Fixed shortest paths with state-dependent mesoscopic corridor loading and tolls."""

    def __init__(self, arc_seconds, arc_corridor, capacity, period_s=380.0):
        super().__init__(arc_seconds)
        arc_corridor = np.asarray(arc_corridor, dtype=int)
        self.capacity = np.asarray(capacity, dtype=float)
        if (arc_corridor.shape != self.distance.shape or self.capacity.ndim != 1
                or not len(self.capacity) or not np.isfinite(self.capacity).all()
                or (self.capacity <= 0).any() or not np.isfinite(period_s) or period_s <= 0
                or (arc_corridor < -1).any() or (arc_corridor >= len(self.capacity)).any()):
            raise ValueError('Invalid corridor map, capacity or period')
        self.period_s = period_s
        self.load_ratio = np.zeros_like(self.capacity)
        self.incidence = np.zeros((*self.distance.shape, len(self.capacity)))
        for origin, dest in zip(*np.where(np.isfinite(self.distance))):
            node = dest
            while node != origin:
                previous = self.predecessor[origin, node]
                if previous < 0:
                    raise RuntimeError('Missing predecessor on reachable path')
                corridor = arc_corridor[previous, node]
                if corridor >= 0:
                    self.incidence[origin, dest, corridor] += 1
                node = previous
        self.phase = np.arange(len(self.capacity)) * 1.7
        self.committed_paths = np.empty((0,len(self.capacity)))

    def reset_episode(self, n):
        self.committed_paths = np.zeros((n,len(self.capacity)))
        self.observe(self.committed_paths.sum(axis=0))

    def observe_active(self, busy):
        """Translate the opaque busy mask to corridor load inside the backend."""
        self.observe(self.committed_paths[busy].sum(axis=0))

    def on_dispatch(self, ids, origin, pickup, dest):
        self.committed_paths[ids] = self.incidence[origin,pickup] + self.incidence[pickup,dest]

    def observe(self, load):
        load = np.asarray(load, dtype=float)
        if load.shape != self.capacity.shape or not np.isfinite(load).all() or (load < 0).any():
            raise ValueError('Expected nonnegative finite counts for each corridor')
        self.load_ratio = load / self.capacity

    def batch(self, speed, origin, dest, t):
        free, _, feasible = super().batch(speed, origin, dest, t)
        incidence = self.incidence[origin, dest]
        cyclic = 0.30 * (1 + np.sin(np.asarray(t)[..., None] * (2 * np.pi / self.period_s) + self.phase))
        pressure = np.minimum(3.0, self.load_ratio + cyclic)
        delay = np.sum(incidence * (5.0 * pressure**2 + 1.0 * pressure), axis=-1)
        toll = np.sum(incidence * (3.0 * pressure**2), axis=-1)
        return free + delay, free + delay + toll, feasible


def quote(oracle, agents, origin, dest, t):
    """Broadcast L4 queries, using the optional backend fast path when available."""
    agents = np.asarray(agents, dtype=object)
    if hasattr(oracle, 'batch'):
        speed = np.fromiter((agent.speed for agent in agents.flat), float, agents.size).reshape(agents.shape)
        return oracle.batch(speed, origin, dest, t)
    agents, origin, dest, t = np.broadcast_arrays(agents, origin, dest, t)
    outputs = [oracle.T(a, int(o), int(d), float(s)) for a, o, d, s in zip(
        agents.flat, origin.flat, dest.flat, t.flat
    )]
    eta, cost, feasible = (np.asarray(column, dtype=dtype).reshape(agents.shape)
                           for column, dtype in zip(zip(*outputs), (float, float, bool))) if outputs else (
                               np.empty(agents.shape), np.empty(agents.shape), np.empty(agents.shape, dtype=bool)
                           )
    return eta, cost, feasible
