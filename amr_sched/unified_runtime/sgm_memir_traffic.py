"""SGM-MEMIR spatiotemporal traffic controller (T6_sgm_memir).

Synthesizes two peer-reviewed 2024-2026 mechanisms on top of the fixed-G3 verified calendar:
1. MEMIR exogenous dual-timescale dwell memory & offline topological haul-corridor
   betweenness prior (Liu et al., 2026) for traffic-aware idle berth repositioning.
2. SGM bounded directional-flow memory (Dutta & Kim, 2026; Chen et al., AAAI 2024)
   with asymmetric empty-vs-loaded detour discipline so loaded deliveries bypass
   congestion while empty deadhead legs never inflate beyond free-flow baseline.

Strictly causal: reads only past exogenous releases, past observed delays, and
already-committed G3 calendar leases. Never modifies frozen assets or G3 invariants.
"""
from __future__ import annotations

from collections import Counter, defaultdict, deque
from math import exp, isfinite
from typing import Any

from amr_sched.rf_mars.schema import BRANCHES

_EMPTY_LOADED_BY_ID: dict[int, tuple[tuple, int, int]] = {}


def empty_and_loaded_lane_seconds(steps) -> tuple[int, int]:
    """Return exact (empty_lane_s, loaded_lane_s) across a three-leg tour."""
    if type(steps) is tuple:
        sid = id(steps)
        hit = _EMPTY_LOADED_BY_ID.get(sid)
        if hit is not None and hit[0] is steps:
            return hit[1], hit[2]
    empty_s = 0
    loaded_s = 0
    phase = 0  # 0: home->pickup (empty), 1: pickup->dropoff (loaded), 2: dropoff->home (empty)
    for step in steps:
        if step.resource.startswith('lane:'):
            if phase == 1:
                loaded_s += int(step.seconds)
            else:
                empty_s += int(step.seconds)
        if step.milestone == 'picked':
            phase = 1
        elif step.milestone == 'delivered':
            phase = 2
    if type(steps) is tuple:
        if len(_EMPTY_LOADED_BY_ID) >= 4096:
            _EMPTY_LOADED_BY_ID.clear()
        _EMPTY_LOADED_BY_ID[sid] = (steps, empty_s, loaded_s)
    return empty_s, loaded_s


def compute_haul_betweenness_prior(router) -> dict[str, float]:
    """Compute offline topological haul-corridor obstruction flow(b) in [0, 1] per node."""
    topology = router.topology
    # Pick representative medium vehicle (or smallest footprint capable) for static OD shortest paths.
    from amr_sched.rf_mars.hetero_fleet import CLASSES
    ref_vehicle = min(CLASSES, key=lambda v: v.footprint)

    counts: Counter[str] = Counter()
    total_paths = 0
    fac = topology.facilities
    od_pairs: list[tuple[str, str]] = []
    for comp in BRANCHES:
        for a_key, b_key in (('disassembly', comp), (comp, 'assembly')):
            for src in fac.get(a_key, ()):
                for dst in fac.get(b_key, ()):
                    if src != dst:
                        od_pairs.append((src, dst))

    for src, dst in od_pairs:
        path = router.path(ref_vehicle, src, dst)
        if not path:
            continue
        total_paths += 1
        visited = {src}
        for arc in path:
            visited.add(arc.target)
        for node in visited:
            counts[node] += 1

    if total_paths == 0:
        return {n: 0.0 for n in topology.nodes}

    # For staging berths that hang off a corridor junction, inherit max neighbor haul exposure too.
    adj: dict[str, set[str]] = defaultdict(set)
    for arc in topology.arcs:
        adj[arc.source].add(arc.target)
        adj[arc.target].add(arc.source)

    raw_score: dict[str, float] = {}
    for node in topology.nodes:
        direct = counts[node] / total_paths
        if node in topology.staging and direct == 0.0:
            nbr_max = max((counts[nb] / total_paths for nb in adj.get(node, ())), default=0.0)
            raw_score[node] = 0.5 * nbr_max
        else:
            raw_score[node] = direct
    peak = max(raw_score.values(), default=0.0)
    if peak <= 0.0:
        return {n: 0.0 for n in topology.nodes}
    return {n: v / peak for n, v in raw_score.items()}


class SGMMemirTrafficController:
    """Causal SGM directional-flow guidance + MEMIR exogenous dwell-memory berth selector."""

    def __init__(
        self,
        router,
        *,
        tau_fast_s: float = 300.0,
        tau_slow_s: float = 1800.0,
        drift_scale: float = 0.30,
        beta_return: float = 1.0,
        psi_flow: float = 25.0,
        kappa_toll: float = 10.0,
        alpha_contraflow: float = 5.0,
        alpha_delay: float = 3.0,
        alpha_platoon: float = 2.0,
        empty_detour_cap_s: int = 0,
        deadhead_penalty_weight: float = 3.0,
    ):
        self.router = router
        self.topology = router.topology
        self.tau_fast_s = float(tau_fast_s)
        self.tau_slow_s = float(tau_slow_s)
        self.drift_scale = float(drift_scale)
        self.beta_return = float(beta_return)
        self.psi_flow = float(psi_flow)
        self.kappa_toll = float(kappa_toll)
        self.alpha_contraflow = float(alpha_contraflow)
        self.alpha_delay = float(alpha_delay)
        self.alpha_platoon = float(alpha_platoon)
        self.empty_detour_cap_s = int(empty_detour_cap_s)
        self.deadhead_penalty_weight = float(deadhead_penalty_weight)

        self.flow_prior: dict[str, float] = compute_haul_betweenness_prior(router)
        self._fast_demand: dict[str, float] = defaultdict(float)
        self._slow_demand: dict[str, float] = defaultdict(float)
        self._last_demand_s: float = 0.0
        self._delays: deque[tuple[float, str, float]] = deque(maxlen=256)
        self._delay_rev: int = 0
        self._dist_cache: dict[tuple[str, str, str], float | None] = {}
        self._cached_epoch: int = -1
        self._cached_delay_rev: int = -1
        self._toll_cache: dict[tuple[str, int, int], float] = {}
        self._loaded_toll_cache: dict[tuple[str, tuple, int], tuple[float, int]] = {}
        self.telemetry: Counter[str] = Counter()

    def clone(self) -> 'SGMMemirTrafficController':
        """Return an isolated copy for shadow/forecast forks (never shares mutable demand/delay state)."""
        other = SGMMemirTrafficController.__new__(SGMMemirTrafficController)
        other.router = self.router
        other.topology = self.topology
        other.tau_fast_s = self.tau_fast_s
        other.tau_slow_s = self.tau_slow_s
        other.drift_scale = self.drift_scale
        other.beta_return = self.beta_return
        other.psi_flow = self.psi_flow
        other.kappa_toll = self.kappa_toll
        other.alpha_contraflow = self.alpha_contraflow
        other.alpha_delay = self.alpha_delay
        other.alpha_platoon = self.alpha_platoon
        other.empty_detour_cap_s = self.empty_detour_cap_s
        other.deadhead_penalty_weight = self.deadhead_penalty_weight
        other.flow_prior = self.flow_prior
        other._fast_demand = defaultdict(float, self._fast_demand)
        other._slow_demand = defaultdict(float, self._slow_demand)
        other._last_demand_s = self._last_demand_s
        other._delays = deque(self._delays, maxlen=self._delays.maxlen)
        other._delay_rev = self._delay_rev
        other._dist_cache = self._dist_cache
        other._cached_epoch = -1
        other._cached_delay_rev = -1
        other._toll_cache = {}
        other._loaded_toll_cache = {}
        other.telemetry = self.telemetry.copy()
        return other

    def _decay_demand(self, now_s: float) -> None:
        dt = float(now_s) - self._last_demand_s
        if dt <= 0.0:
            return
        df = exp(-dt / self.tau_fast_s)
        ds = exp(-dt / self.tau_slow_s)
        for k in list(self._fast_demand):
            self._fast_demand[k] *= df
            if self._fast_demand[k] < 1e-9:
                del self._fast_demand[k]
        for k in list(self._slow_demand):
            self._slow_demand[k] *= ds
            if self._slow_demand[k] < 1e-9:
                del self._slow_demand[k]
        self._last_demand_s = float(now_s)

    def observe_release(self, now_s: float, origin_node: str) -> None:
        """Exogenous job release deposit (MEMIR Principle P2: never called by policy choices)."""
        if not origin_node or origin_node not in self.topology.nodes:
            return
        now = float(now_s)
        if now >= self._last_demand_s:
            self._decay_demand(now)
        self._fast_demand[origin_node] += 1.0
        self._slow_demand[origin_node] += 1.0
        self.telemetry['exogenous_release_deposits'] += 1

    def observe_delay(self, now_s: float, resource: str, delay_s: float) -> None:
        """Record causal execution/reservation delay on a lane or corridor."""
        if resource and delay_s > 0.0 and isfinite(delay_s):
            self._delays.append((float(now_s), resource, float(delay_s)))
            self._delay_rev += 1

    def demand_distribution(self, now_s: float) -> dict[str, float]:
        """Adaptive dual-timescale pickup probability vector over active pickup origins."""
        if float(now_s) > self._last_demand_s:
            self._decay_demand(float(now_s))
        keys = set(self._fast_demand) | set(self._slow_demand)
        if not keys:
            return {}
        f_sum = sum(self._fast_demand.values())
        s_sum = sum(self._slow_demand.values())
        if f_sum <= 0.0 and s_sum <= 0.0:
            return {}
        pf = {k: self._fast_demand.get(k, 0.0) / f_sum for k in keys} if f_sum > 0.0 else {}
        ps = {k: self._slow_demand.get(k, 0.0) / s_sum for k in keys} if s_sum > 0.0 else pf
        if not pf:
            return ps
        tv = 0.5 * sum(abs(pf.get(k, 0.0) - ps.get(k, 0.0)) for k in keys)
        w_fast = min(1.0, tv / max(1e-6, self.drift_scale))
        return {k: w_fast * pf.get(k, 0.0) + (1.0 - w_fast) * ps.get(k, 0.0) for k in keys}

    def _dist(self, vehicle, src: str, dst: str) -> float | None:
        key = (vehicle.name, src, dst)
        if key not in self._dist_cache:
            self._dist_cache[key] = self.router.distance(vehicle, src, dst)
        return self._dist_cache[key]

    def rank_berths(self, engine, agent, destination: str, *, max_candidates: int = 3) -> list[str]:
        """Select capacity-safe staging berths using MEMIR 1-median + haul-betweenness prior."""
        occupied: dict[str, list[int]] = defaultdict(list)
        for a in engine.agents:
            occupied[a.home].append(a.vehicle.footprint)
            if a.id in engine._berth_pending:
                occupied[engine._berth_pending[a.id]].append(a.vehicle.footprint)

        demand = self.demand_distribution(engine.now)
        home_dist = self._dist(agent.vehicle, destination, agent.home)
        candidates: list[tuple[float, float, str]] = []
        for berth in engine.topology.staging:
            if berth == agent.home:
                continue
            units = occupied.get(berth, ())
            if not engine.topology.nodes[berth].capacity.fits(len(units) + 1, sum(units) + agent.vehicle.footprint):
                continue
            ret_d = self._dist(agent.vehicle, destination, berth)
            if ret_d is None:
                continue
            # Do not choose a berth that increases return deadhead unless demand proximity justifies it.
            exp_next = 0.0
            if demand:
                total_w = 0.0
                for origin, prob in demand.items():
                    d_pick = self._dist(agent.vehicle, berth, origin)
                    if d_pick is not None:
                        exp_next += prob * d_pick
                        total_w += prob
                if total_w > 0.0:
                    exp_next /= total_w
            score = exp_next + self.beta_return * ret_d + self.psi_flow * self.flow_prior.get(berth, 0.0)
            candidates.append((score, ret_d, berth))
        if not candidates:
            return []
        self.telemetry['memir_berth_queries'] += 1
        # Only propose alternative berths that strictly improve expected 2-leg cycle deadhead
        # (current return + expected next pickup) plus corridor obstruction vs staying home.
        home_exp_next = 0.0
        if demand:
            tw = 0.0
            for origin, prob in demand.items():
                dp = self._dist(agent.vehicle, agent.home, origin)
                if dp is not None:
                    home_exp_next += prob * dp
                    tw += prob
            if tw > 0.0:
                home_exp_next /= tw
        home_score = (home_exp_next + self.beta_return * (home_dist or 0.0)
                      + self.psi_flow * self.flow_prior.get(agent.home, 0.0))
        improving = [
            (sc, rd, b) for sc, rd, b in candidates
            if sc < home_score - 3.0 and (home_dist is None or rd <= home_dist)
        ]
        ranked = sorted(improving, key=lambda x: (x[0], x[1], x[2]))
        chosen = [b for _, _, b in ranked[:max_candidates]]
        # Also keep up to max_candidates non-deadhead-increasing nearest free berths so
        # congested home spurs can still divert cleanly without ever inflating empty distance.
        if len(chosen) < max_candidates:
            non_increasing = sorted(
                ((rd, sc, b) for sc, rd, b in candidates if home_dist is None or rd <= home_dist),
                key=lambda x: (x[0], x[1], x[2]),
            )
            for _, _, b in non_increasing:
                if b not in chosen:
                    chosen.append(b)
                    if len(chosen) >= max_candidates:
                        break
        return chosen

    def directional_toll(self, calendar, resource: str, at_s: float, *, direction: int = 0) -> float:
        """Bounded SGM directional-flow surcharge in [0, kappa_toll] from committed G3 leases.

        Cache is keyed strictly by exact integer second `at_i`, `calendar.epoch`, and
        monotonic `self._delay_rev` so repeated queries stay 100% call-order independent
        even after the 256-entry delay ring buffer saturates.
        """
        at_i = int(at_s)
        if calendar.epoch != self._cached_epoch or self._delay_rev != self._cached_delay_rev:
            self._toll_cache.clear()
            self._loaded_toll_cache.clear()
            self._cached_epoch = calendar.epoch
            self._cached_delay_rev = self._delay_rev
        cache_key = (resource, direction, at_i)
        if cache_key in self._toll_cache:
            val = self._toll_cache[cache_key]
            if val > 0.0:
                self.telemetry['sgm_nonzero_directional_tolls'] += 1
            return val

        window_start = float(at_i)
        window_end = window_start + 60.0
        opp_load = 0.0
        same_load = 0.0
        meta = calendar.follow_meta.get(resource)
        if meta is not None:
            corr = f"corridor:{meta['group_id']}"
            for a, b, d, *_ in calendar.follow_bookings.get(corr, ()):
                if a >= window_end:
                    break
                if b <= window_start:
                    continue
                ov = (min(b, window_end) - max(a, window_start)) / 60.0
                if direction and d == direction:
                    same_load += ov
                else:
                    opp_load += ov
        else:
            for key, _ in calendar.resources(resource):
                for a, b, *_ in calendar.bookings.get(key, ()):
                    if a >= window_end:
                        break
                    if b <= window_start:
                        continue
                    opp_load += (min(b, window_end) - max(a, window_start)) / 60.0

        delay_load = 0.0
        for t_obs, res_obs, d_obs in self._delays:
            age = window_start - t_obs
            if 0.0 <= age < 180.0 and res_obs == resource:
                delay_load += min(1.0, d_obs / 30.0) * (1.0 - age / 180.0)

        raw = self.alpha_contraflow * opp_load + self.alpha_delay * delay_load - self.alpha_platoon * same_load
        val = min(self.kappa_toll, max(0.0, raw))
        self._toll_cache[cache_key] = val
        if val > 0.0:
            self.telemetry['sgm_nonzero_directional_tolls'] += 1
        return val

    def loaded_leg_toll(self, calendar, arc_endpoints: dict, start_node: str, steps, depart_s: int) -> float:
        """Compute bounded directional-flow toll strictly on the loaded delivery leg (leg 1)."""
        if calendar.epoch != self._cached_epoch or self._delay_rev != self._cached_delay_rev:
            self._toll_cache.clear()
            self._loaded_toll_cache.clear()
            self._cached_epoch = calendar.epoch
            self._cached_delay_rev = self._delay_rev
        lkey = (start_node, id(steps), depart_s)
        hit = self._loaded_toll_cache.get(lkey)
        if hit is not None and hit[0] is steps:
            val, nonzero_cnt = hit[1], hit[2]
            if nonzero_cnt:
                self.telemetry['sgm_nonzero_directional_tolls'] += nonzero_cnt
            return val
        before_cnt = self.telemetry['sgm_nonzero_directional_tolls']
        t = depart_s
        cur = start_node
        phase = 0
        total = 0.0
        for step in steps:
            if step.resource.startswith('lane:'):
                nxt = arc_endpoints.get((step.resource, cur))
                if phase == 1:
                    direction = calendar.follow_directions.get((step.resource, cur, nxt), 0)
                    total += self.directional_toll(calendar, step.resource, t, direction=direction)
                if nxt is not None:
                    cur = nxt
            elif step.resource.startswith('node:'):
                cur = step.resource.removeprefix('node:')
            if step.milestone == 'picked':
                phase = 1
            elif step.milestone == 'delivered':
                phase = 2
            t += step.seconds
        nonzero_cnt = self.telemetry['sgm_nonzero_directional_tolls'] - before_cnt
        if len(self._loaded_toll_cache) >= 4096:
            self._loaded_toll_cache.clear()
        self._loaded_toll_cache[lkey] = (steps, total, nonzero_cnt)
        return total

    def allows_candidate(self, baseline_empty_s: int, cand_empty_s: int, *, finish_gain_s: float = 0.0) -> bool:
        """Enforce SGM empty-detour cap and Pareto deadhead-efficiency ratio."""
        delta_empty = cand_empty_s - baseline_empty_s
        if delta_empty <= 0:
            return True
        if delta_empty > self.empty_detour_cap_s:
            return False
        return finish_gain_s >= self.deadhead_penalty_weight * delta_empty

    def diagnostics(self) -> dict[str, Any]:
        return dict(
            flow_prior_nodes=len(self.flow_prior),
            active_demand_origins=len(self._fast_demand),
            empty_detour_cap_s=self.empty_detour_cap_s,
            telemetry=dict(self.telemetry),
        )
