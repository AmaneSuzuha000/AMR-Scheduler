"""W3 dispatch arms using RF-MARS guarded execution and process state."""
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass, replace
from itertools import count
from math import ceil
from time import perf_counter_ns

import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.sparse import csr_matrix

from amr_sched.rf_mars.hetero_fleet import CLASSES, PAYLOAD_UNITS
from amr_sched.rf_mars.kitting_dag import make_workload
from amr_sched.rf_mars.schema import BRANCHES
from amr_sched.rf_mars.simulator import Simulator
from amr_sched.rf_mars.kitting_dag import BackgroundMove, Workload

NEAREST, EDF, CRITICAL, MESO, OR, DFL, RL, ORACLE = (
    'Nearest_Compat', 'EDF_Compat', 'CriticalPath_Kitting', 'MesoTE_Compat',
    'OR_ScarcityKitting_Shadow', 'DFL_Counterfactual_Value',
    'RL01_ValueGuided_Dispatch', 'Lookahead_ScarcityKitting_Oracle',
)
BASELINES = (NEAREST, EDF, CRITICAL, MESO)
MAIN = (*BASELINES, OR, DFL, RL, ORACLE)
NO_CAP, NO_KIT, NO_MESO, NO_LOOK = (
    'OR_WithoutScarcity', 'OR_WithoutKitting', 'MesoTE_WithoutCongestion', 'Oracle_WithoutFuture',
)
ABLATIONS = (NO_CAP, NO_KIT, NO_MESO, NO_LOOK)
CLASS_INDEX = {c: i for i, c in enumerate(CLASSES)}
MIN_CLASS = {b: max(i for i, c in enumerate(CLASSES) if c.permits(b, PAYLOAD_UNITS[b])) for b in BRANCHES}
BRANCH_INDEX = {b: i for i, b in enumerate(BRANCHES)}
NOMINAL = dict(zip(('disassembly', *BRANCHES, 'assembly'), (560, 1700, 1420, 1100, 770, 740)))
BUCKET, ROAD_WINDOW, PIPE_WINDOW = 120, 720, 480
SCALE, GAMMA = 1200, 0.98
EDGE_NAMES = ('bias', 'heavy', 'medium', 'bogie', 'wheelset_or_coupler', 'background', 'return',
              'tour', 'pickup', 'age', 'deadline_slack', 'returns', 'join_eta', 'marginal_join',
              'scarcity', 'substitution', 'congestion', 'bogie_pressure', 'medium_pressure',
              'queue_size', 'critical_substitution', 'near_join_return', 'scarce_substitution',
              'tight_bogie', 'tight_join')
GLOBAL_NAMES = ('bias', 'pending_heavy', 'pending_medium', 'pending_light', 'idle_heavy',
                'idle_medium', 'idle_light', 'unjoined', 'half_joined', 'overdue', 'time')


def workload_for(seed):
    from random import Random
    workload = make_workload(seed)
    rng = Random(f'RF-MARS W3 paired mix {seed}')
    moves = []
    for wave in range(6):
        for delay, components in (
            (35, ('bogie',) + ('wheelset',) * 4 + ('coupler',) * 2 + ('brake_valve',) * 5),
            (630, ('bogie',) * 2 + ('wheelset',) * 4 + ('coupler',) * 3 + ('brake_valve',) * 3),
        ):
            for component in components:
                moves.append(BackgroundMove(len(moves), wave * 10800 + delay + rng.randint(0, 120),
                                            component, bool(rng.getrandbits(1)), rng.randrange(12)))
    return Workload(workload.wagons, tuple(moves))


@dataclass
class Frame:
    agents: list
    jobs: list
    rr: np.ndarray
    cc: np.ndarray
    keys: list
    unique: list
    groups: np.ndarray
    pickup: np.ndarray
    delivery: np.ndarray
    tour: np.ndarray
    agent_class: np.ndarray
    required: np.ndarray
    age: np.ndarray
    wagon_age: np.ndarray
    eta: np.ndarray | None = None
    siblings: np.ndarray | None = None
    returns: np.ndarray | None = None
    mu: np.ndarray | None = None
    pi: np.ndarray | None = None
    pressure: np.ndarray | None = None
    footprint: object = None
    road_fixed: np.ndarray | None = None
    road_self: np.ndarray | None = None
    features: np.ndarray | None = None
    global_features: np.ndarray | None = None


class DispatchSim(Simulator):
    def __init__(self, topology, workload, config, arm, model=None, collector=None, explore=None):
        self.road_agents = {}
        self.trip_end = {}
        self.delivery_eta = {}
        self.branch_jobs = {}
        self.active_process = {}
        self.forecast_discrepancy = Counter()
        self.pending_classes = np.zeros(3, dtype=int)
        self.last_accounted = 0
        self.heavy_seconds = Counter()
        self.transport_counts = Counter()
        self.audit = Counter()
        self.wall_ms = []
        self.wake_at = None
        self.is_fork = False
        self.unjoined = set()
        self.collector, self.explore = collector, explore
        self.arm, self.model = arm, model
        super().__init__(topology, workload, config)
        self.fleet_counts = np.bincount([CLASS_INDEX[a.vehicle] for a in self.agents], minlength=3)
        self.background_pipeline = tuple(sorted(workload.background, key=lambda m: m.release_s)) if arm == ORACLE else ()
        self._background_times = np.array([m.release_s for m in self.background_pipeline])
        self.geometry = {}
        self.branch_geometry = {}

    def _start_process(self, stage, facility):
        key = stage, facility
        queue = self.facility_queues[key]
        if key not in self.facility_busy and queue:
            self.active_process[key] = (self.now, queue[0])
        super()._start_process(stage, facility)

    def _end_process(self, wagon, stage, facility):
        del self.active_process[stage, facility]
        super()._end_process(wagon, stage, facility)

    def _enqueue_process(self, wagon, stage):
        if stage == 'disassembly':
            self.unjoined.add(wagon.spec.id)
        elif stage == 'assembly':
            self.unjoined.remove(wagon.spec.id)
        super()._enqueue_process(wagon, stage)

    def _create_job(self, component, origin, destination, phase, wagon=None):
        super()._create_job(component, origin, destination, phase, wagon)
        job = self.jobs[-1]
        self.pending_classes[MIN_CLASS[component]] += 1
        if wagon is not None:
            self.branch_jobs[wagon.spec.id, component, phase] = job

    def _at(self, time, callback, *args):
        if callback == self._guarded_next and args[0].index == -1:
            agent = args[0]
            finish = time
            for step in agent.steps:
                finish += step.seconds
                if step.milestone == 'delivered':
                    self.delivery_eta[agent.job.id] = finish
            self.trip_end[agent.id] = finish
        super()._at(time, callback, *args)

    def _guarded_next(self, agent):
        if agent.index == -1 and agent.vehicle == CLASSES[0]:
            self.road_agents[agent.id] = agent.job.component != 'bogie'
        super()._guarded_next(agent)

    def _begin_step(self, agent, step):
        if step.milestone == 'home':
            self.road_agents.pop(agent.id, None)
        super()._begin_step(agent, step)

    def _assign(self, agent, job):
        if not self.is_fork and CLASS_INDEX[agent.vehicle] == 0:
            self.transport_counts['heavy_assignments'] += 1
            if job.component != 'bogie':
                self.transport_counts['heavy_substitutions'] += 1
                self.transport_counts['heavy_substitution_with_queued_bogie'] += int(self.pending_classes[0] > 0)
        self.pending_classes[MIN_CLASS[job.component]] -= 1
        super()._assign(agent, job)

    def _account(self, time):
        dt = time - self.last_accounted
        self.last_accounted = time
        substitutions = sum(self.road_agents.values())
        self.heavy_seconds['active'] += dt * len(self.road_agents)
        self.heavy_seconds['substitution'] += dt * substitutions
        if self.pending_classes[0] > 0:
            self.heavy_seconds['substitution_with_queued_bogie'] += dt * substitutions
            self.heavy_seconds['bogie_queue_wall_s'] += dt
            self.heavy_seconds['bogie_queue_job_s'] += dt * int(self.pending_classes[0])

    def _settle(self):
        if not self.is_fork:
            self._account(self.now)
        super()._settle()

    def _wake(self, when):
        if self.wake_at == when:
            self.wake_at = None
            self.dirty = True

    def _schedule_wake(self):
        when = self.now + 120
        if (self.wake_at is None or when < self.wake_at) and when <= self.config.horizon_s:
            self.wake_at = when
            self._at(when, self._wake, when)

    def _profile(self, agent, job):
        key = agent.vehicle, agent.home, job.origin, job.destination
        if key not in self.geometry:
            steps = self._route(agent, job)
            if steps is None:
                self.geometry[key] = None
            else:
                offset, pickup, delivery = 0, 0, 0
                entries = {}
                for step in steps:
                    end = offset + step.seconds
                    weight = (1.0 if delivery == 0 and pickup == 0 else 0.55)
                    for bucket in range(offset // BUCKET, min(ceil(end / BUCKET), ROAD_WINDOW // BUCKET)):
                        overlap = max(0, min(end, (bucket + 1) * BUCKET) - max(offset, bucket * BUCKET))
                        resource = self.topology.resources[step.resource]
                        amount = weight * overlap / BUCKET * max(1 / resource.slots,
                                                                 agent.vehicle.footprint / resource.units)
                        item = (step.resource, bucket)
                        entries[item] = entries.get(item, 0) + amount
                    if step.milestone == 'picked':
                        pickup = end
                    if step.milestone == 'delivered':
                        delivery = end
                    offset = end
                self.geometry[key] = (pickup - agent.vehicle.dock_s, delivery, offset, entries)
        return key, self.geometry[key]

    def _frame(self):
        agents = [self.agents[i] for i in sorted(self.idle)]
        jobs = sorted(self.pending.values(), key=lambda j: j.id)
        ii, jj, keys, unique, groups, values = [], [], [], {}, [], []
        for i, a in enumerate(agents):
            for j, job in enumerate(jobs):
                if not a.vehicle.permits(job.component, job.payload):
                    continue
                key, data = self._profile(a, job)
                if data is None:
                    continue
                ii.append(i)
                jj.append(j)
                keys.append(key)
                groups.append(unique.setdefault(key, len(unique)))
                values.append(data[:3])
        if not ii:
            return None
        rr, cc = np.asarray(ii), np.asarray(jj)
        ages = [self.now - j.released_s for j in jobs]
        wagon_ages = [self.now - self.wagons[j.wagon].spec.release_s if j.wagon is not None else 0 for j in jobs]
        pickup, delivery, tour = np.asarray(values, dtype=float).T
        return Frame(agents, jobs, rr, cc, keys, list(unique), np.asarray(groups), pickup, delivery, tour,
                     np.asarray([CLASS_INDEX[a.vehicle] for a in agents])[rr],
                     np.asarray([MIN_CLASS[j.component] for j in jobs])[cc],
                     np.asarray(ages, dtype=float)[cc], np.asarray(wagon_ages, dtype=float)[cc])

    def _service_duration(self, stage, wagon, exact):
        if not exact:
            return NOMINAL[stage]
        return wagon.spec.disassembly_s if stage == 'disassembly' else wagon.spec.service_s[BRANCH_INDEX[stage]]

    def _residual(self, stage, facility, exact=False):
        state = self.active_process.get((stage, facility))
        if state is None:
            return 0
        start, w = state
        left = self._service_duration(stage, w, exact) - (self.now - start)
        return max(0 if exact else min(90, max(1, (self.now - start) // 6)), left)

    def _forecast(self, exact):
        result = [[], []]
        for stage in ('disassembly', 'bogie', 'wheelset', 'coupler'):
            classes = (0, 1, 1) if stage == 'disassembly' else (MIN_CLASS[stage],)
            for facility in self.topology.facilities[stage]:
                queue = self.facility_queues.get((stage, facility), ())
                time = self._residual(stage, facility, exact)
                if (stage, facility) in self.active_process and time <= PIPE_WINDOW:
                    for c in classes:
                        result[c].append(time)
                for wagon in queue:
                    time += self._service_duration(stage, wagon, exact)
                    if time > PIPE_WINDOW:
                        break
                    for c in classes:
                        result[c].append(time)
        if exact:
            start, stop = np.searchsorted(self._background_times, (self.now, self.now + PIPE_WINDOW), side='right')
            for move in self.background_pipeline[start:stop]:
                c = MIN_CLASS[move.component]
                if c < 2:
                    result[c].append(move.release_s - self.now)
        return result

    def _branch_times(self, wagon, component):
        origin, branch, assembly = (self._wagon_facility(s, wagon) for s in ('disassembly', component, 'assembly'))
        key = component, origin, branch, assembly
        if key not in self.branch_geometry:
            c = CLASSES[MIN_CLASS[component]]
            a = [(self.router.distance(c, home, origin), self.router.distance(c, home, branch))
                 for home in self.topology.staging]
            timing = []
            for pos, p, q in ((0, origin, branch), (1, branch, assembly)):
                transit = self.router.distance(c, p, q)
                candidates = [pair[pos] for pair in a if pair[pos] is not None]
                timing.append((min(candidates) if candidates else 900) + (transit if transit is not None else 900)
                              + 2 * c.dock_s - 2)
            self.branch_geometry[key] = branch, *timing
        return self.branch_geometry[key]

    def _kit(self, f):
        projections = {}
        for wid in dict.fromkeys(j.wagon for j in f.jobs if j.wagon is not None):
            w = self.wagons[wid]
            tails, arrivals, n_returns = {}, {}, 0
            for component, b in w.branches.items():
                c = MIN_CLASS[component]
                queue_wait = min(1500, 90 * max(0, self.pending_classes[c] - self.fleet_counts[c])
                                 / max(1, self.fleet_counts[c]))
                facility, outbound_nominal, return_nominal = self._branch_times(w, component)
                service_queue = self.facility_queues.get((component, facility), ())
                stage_wait = self._residual(component, facility) + len(service_queue) * NOMINAL[component]
                full_tail = NOMINAL[component] + return_nominal + queue_wait
                if b.returned_s is not None:
                    end = b.returned_s - self.now
                    tail = 0
                    n_returns += 1
                elif b.service_end_s is not None:
                    job = self.branch_jobs[wid, component, 'return']
                    end = (self.delivery_eta[job.id] - self.now if job.id in self.delivery_eta
                           else return_nominal + queue_wait)
                    tail = 0
                elif b.service_start_s is not None:
                    end = self._residual(component, facility) + return_nominal + queue_wait
                    tail = full_tail
                elif b.outbound_arrival_s is not None:
                    ahead = next(i for i, member in enumerate(service_queue) if member is w)
                    end = self._residual(component, facility) + ahead * NOMINAL[component] + full_tail
                    tail = full_tail
                else:
                    job = self.branch_jobs[wid, component, 'outbound']
                    arrival = (self.delivery_eta[job.id] - self.now if job.id in self.delivery_eta
                               else outbound_nominal + queue_wait)
                    tail = full_tail + max(0, stage_wait - arrival)
                    end = arrival + tail
                arrivals[component], tails[component] = end, tail
            projections[wid] = arrivals, tails, n_returns
        eta, siblings, returns, kit = [], [], [], []
        for job in f.jobs:
            if job.wagon is None:
                eta.append(0)
                siblings.append(0)
                returns.append(0)
                kit.append(0)
                continue
            arrivals, tails, n = projections[job.wagon]
            eta.append(max(arrivals.values()))
            siblings.append(max(t for b, t in arrivals.items() if b != job.component))
            returns.append(n)
            kit.append(tails[job.component] if job.phase == 'outbound' else 0)
        f.eta, f.siblings, f.returns = (np.asarray(v, dtype=float)[f.cc] for v in (eta, siblings, returns))
        finish = f.delivery + np.asarray(kit)[f.cc]
        wagon = np.asarray([j.wagon is not None for j in f.jobs])[f.cc]
        # Delay one median service opportunity, with a larger delay under same-class pressure.
        defer = 240 + 45 * np.minimum(6, self.pending_classes[f.required] / self.fleet_counts[f.required])
        marginal = np.maximum(finish + defer, f.siblings) - np.maximum(finish, f.siblings)
        slack = 10800 - NOMINAL['assembly'] - f.wagon_age - f.eta
        f.mu = wagon * marginal * (0.70 + 0.17 * f.returns + 0.45 * np.exp(-np.abs(slack) / 1800))

    def _scarcity(self, f, exact):
        future = self._forecast(exact)
        now = self.now
        pi = np.zeros(len(f.rr))
        pressure = np.zeros(2)
        for c in (0, 1):
            same_class = [a for a in self.agents if CLASS_INDEX[a.vehicle] == c]
            available = sum(a.id in self.idle for a in same_class)
            later = np.array([max(0, self.trip_end[a.id] - now) for a in same_class if a.id not in self.idle])
            busy = float(np.minimum(later / PIPE_WINDOW, 1).sum())
            pressure[c] = (float(self.pending_classes[c]) + 0.5 * len(future[c]) + 0.35 * busy) / len(same_class)
            indices = np.flatnonzero((f.agent_class == c) & (f.required > c))
            if not len(indices):
                continue
            intervals = f.tour[indices, None]
            releases = np.asarray(future[c], dtype=float)[None, :]
            pipeline = np.clip((intervals - releases) / PIPE_WINDOW, 0, 1).sum(axis=1)
            returns = np.clip((intervals - later[None, :]) / PIPE_WINDOW, 0, 1).sum(axis=1)
            shortage = (float(self.pending_classes[c]) + pipeline + 0.35 * busy - available - returns
                        + 0.45) / len(same_class)
            marginal = np.maximum(0, shortage + 1 / len(same_class)) ** 2 - np.maximum(0, shortage) ** 2
            pi[indices] = (2050 if c == 0 else 1750) * marginal
        f.pi, f.pressure = pi, pressure
        if exact and not self.is_fork:
            forecast = self._forecast(False)
            for c in (0, 1):
                name = CLASSES[c].name
                self.forecast_discrepancy[f'{name}_announced'] += len(future[c])
                self.forecast_discrepancy[f'{name}_estimated'] += len(forecast[c])
                self.forecast_discrepancy[f'{name}_different_epochs'] += int(sorted(future[c]) != sorted(forecast[c]))

    def _road(self, f):
        lookup, rows, columns, data = {}, [], [], []
        for r, key in enumerate(f.unique):
            for item, value in self.geometry[key][3].items():
                rows.append(r)
                columns.append(lookup.setdefault(item, len(lookup)))
                data.append(value)
        footprint = csr_matrix((data, (rows, columns)), shape=(len(f.unique), len(lookup)))
        now = self.now
        fixed = np.zeros(len(lookup))
        for (resource, bucket), i in lookup.items():
            start, stop = now + bucket * BUCKET, now + (bucket + 1) * BUCKET
            cap = self.topology.resources[resource]
            for a, b, units in self.calendar.bookings.get(resource, ()):
                if a >= stop:
                    break
                fixed[i] += max(0, min(b, stop) - max(a, start)) / BUCKET * max(1 / cap.slots, units / cap.units)
            # Only blockages already active are visible to dispatch; execution uses W2's guarded calendar.
            if self.active_closures[resource]:
                fixed[i] += 1.0 * (bucket == 0)
        f.footprint, f.road_fixed = footprint, fixed
        f.road_self = 0.5 * np.asarray(footprint.multiply(footprint).sum(axis=1)).ravel()
        return 120 * (footprint @ fixed + f.road_self)[f.groups]

    def _features(self, f, road):
        j = [f.jobs[i] for i in f.cc]
        ret = np.asarray([x.phase == 'return' for x in j])
        background = np.asarray([x.wagon is None for x in j])
        tight = np.exp(-np.abs(10800 - f.wagon_age - f.eta - NOMINAL['assembly']) / 1800) * ~background
        sub = f.agent_class < f.required
        h_pressure, m_pressure = np.minimum(f.pressure, 8) / 4
        clip = lambda x: np.clip(x, -3, 3)
        f.features = np.column_stack((np.ones(len(j)), f.agent_class == 0, f.agent_class == 1,
                                      f.required == 0, f.required == 1, background, ret,
                                      clip(f.tour / 700), clip(f.pickup / 250), clip(f.age / 1200),
                                      clip((10800 - f.wagon_age - f.eta) / 3600) * ~background,
                                      f.returns / 3, clip(f.eta / 2800), f.mu / 500, clip(f.pi / 700), sub,
                                      clip(road / 120), np.full(len(j), h_pressure), np.full(len(j), m_pressure),
                                      np.full(len(j), min(3, len(f.jobs) / 16)), sub * f.mu / 500,
                                      ret * f.returns / 3, sub * clip(f.pi / 700), tight * (f.required == 0),
                                      tight * f.mu / 500))

    def state_features(self):
        idle = np.bincount([CLASS_INDEX[self.agents[i].vehicle] for i in self.idle], minlength=3)
        unjoined = [self.wagons[i] for i in self.unjoined]
        half = sum(sum(b.returned_s is not None for b in w.branches.values()) >= 2 for w in unjoined)
        overdue = sum(w.spec.release_s + 10800 < self.now for w in unjoined)
        return np.r_[1, np.minimum(self.pending_classes / 12, 4), idle / self.fleet_counts,
                     len(unjoined) / 12, half / 12, overdue / 12, self.now / self.config.horizon_s]

    def _base_score(self, f, arm):
        wagon = np.asarray([j.wagon is not None for j in f.jobs])[f.cc]
        priority = (np.minimum(f.age, 5400) * 0.20 + wagon * (100 + 170 * np.exp(
            -np.abs(10800 - f.wagon_age - f.delivery - 1700) / 3000)))
        # Common immediate objective, in seconds-equivalent utility.
        score = 1400 - np.minimum(850, 0.76 * f.tour) + priority
        road = np.zeros(len(score)) if arm == NO_MESO else self._road(f)
        need_kit = arm not in (MESO, NO_KIT, NO_MESO) or self.collector is not None
        need_cap = arm not in (MESO, NO_CAP, NO_MESO) or self.collector is not None
        if need_kit:
            self._kit(f)
        if need_cap:
            self._scarcity(f, exact=arm == ORACLE)
        if need_kit and arm not in (MESO, NO_KIT, NO_MESO):
            score += 1.30 * f.mu
        if need_cap and arm not in (MESO, NO_CAP, NO_MESO):
            score -= f.pi
        # Aged jobs progressively regain dispatch priority even under sustained capability demand.
        score += np.maximum(0, f.age - 4200) * 0.6
        if arm in (DFL, RL) or self.collector is not None:
            self._features(f, road)
        return score, road

    @staticmethod
    def _hungarian(f, scores, force=None, forbid_job=None):
        costs = np.full((len(f.agents), len(f.jobs) + len(f.agents)), 1e12)
        costs[:, len(f.jobs):] = 0
        costs[f.rr, f.cc] = -scores + 1e-7 * (f.cc + f.rr / (1 + len(f.agents)))
        if forbid_job is not None:
            costs[:, forbid_job] = 1e12
        if force is not None:
            row, col = f.rr[force], f.cc[force]
            costs[row, :] = 1e12
            costs[:, col] = 1e12
            costs[row, col] = -1e9
        rows, cols = linear_sum_assignment(costs)
        selected = {(r, c) for r, c in zip(rows, cols) if c < len(f.jobs) and costs[r, c] < 0}
        return np.asarray([i for i, (r, c) in enumerate(zip(f.rr, f.cc)) if (r, c) in selected], dtype=int)

    def _match(self, f, score, road, force=None, forbid_job=None):
        first = self._hungarian(f, score - road, force, forbid_job)
        if f.footprint is None or len(first) < 2:
            return first
        def load(chosen):
            return np.asarray(f.footprint[f.groups[chosen]].sum(axis=0)).ravel()
        projected = load(first)
        # One damped reprice, with self-footprints removed for incumbents.
        feedback = 60 * (f.footprint @ projected)[f.groups]
        self_price = 120 * f.road_self[f.groups[first]]
        feedback[first] -= self_price
        second = self._hungarian(f, score - road - feedback, force, forbid_job)
        def objective(chosen, extra):
            return score[chosen].sum() - 120 * (np.dot(f.road_fixed, extra) + 0.5 * np.dot(extra, extra))
        return second if objective(second, load(second)) > objective(first, projected) + 1e-9 else first

    def _greedy(self, f):
        if self.arm == NEAREST:
            order = np.lexsort((f.rr, f.cc, f.tour, f.pickup))
        elif self.arm == EDF:
            due = np.asarray([j.due_s for j in f.jobs])[f.cc]
            order = np.lexsort((f.rr, f.cc, f.tour, f.pickup, due))
        else:
            self._kit(f)
            due = np.asarray([j.due_s for j in f.jobs])[f.cc]
            background = np.asarray([j.wagon is None for j in f.jobs])[f.cc]
            promoted = f.age >= 3600
            bottleneck = f.mu > 1e-9
            order = np.lexsort((f.rr, f.cc, f.tour, due, -f.mu, f.eta, -f.returns, ~bottleneck,
                                background & ~promoted))
        rows, columns, chosen = set(), set(), []
        for i in order:
            r, c = f.rr[i], f.cc[i]
            if r not in rows and c not in columns:
                chosen.append(i)
                rows.add(r)
                columns.add(c)
                if len(rows) == len(f.agents):
                    break
        return np.asarray(chosen, dtype=int)

    def _apply(self, f, selected):
        self.calendar.prune(self.now)
        # Within a deadline, give capability-exclusive work first claim on reservations.
        ordered = sorted(selected, key=lambda i: (f.jobs[f.cc[i]].due_s, f.required[i], f.cc[i], f.rr[i]))
        for k in ordered:
            self._assign(f.agents[f.rr[k]], f.jobs[f.cc[k]])
        if len(selected) < len(f.agents) and self.pending:
            chosen_rows, chosen_columns = set(f.rr[selected]), set(f.cc[selected])
            if any(r not in chosen_rows and c not in chosen_columns for r, c in zip(f.rr, f.cc)):
                if not self.is_fork:
                    self.audit['elective_idle_epochs'] += 1
                self._schedule_wake()

    def _dispatch(self):
        self.dirty = False
        if not self.idle or not self.pending:
            return
        self.dispatch_events += 1
        if not self.is_fork:
            start_wall = perf_counter_ns()
        f = self._frame()
        if f is None:
            return
        if self.arm in BASELINES[:3]:
            chosen = self._greedy(f)
        else:
            score, road = self._base_score(f, self.arm)
            if self.arm == DFL:
                correction = np.clip(f.features @ self.model, -1.5, 1.5)
                decision_score = score + 290 * correction
            elif self.arm == RL:
                decision_score = score + GAMMA * SCALE * (f.features @ self.model[len(GLOBAL_NAMES):])
            else:
                decision_score = score
            if self.explore is not None:
                decision_score = decision_score + self.explore.gumbel(0, 265, len(score))
            chosen = self._match(f, decision_score, road)
        if not self.is_fork:
            self.wall_ms.append((perf_counter_ns() - start_wall) / 1e6)
            self.audit['actionable_epochs'] += 1
            self.audit['contested_epochs'] += int(len(set(f.cc)) > len(chosen) and len(f.cc) > 1)
            self.audit['substitution_available_epochs'] += int(np.any(f.agent_class < f.required))
            self.audit['heavy_substitution_with_bogie_choice_epochs'] += int(
                np.any((f.agent_class == 0) & (f.required > 0)) and np.any(f.required == 0))
            if self.arm in (OR, DFL, RL) and self.collector is None:
                if self.arm == OR:
                    no_cap = self._match(f, score + f.pi, road)
                    no_kit = self._match(f, score - 1.30 * f.mu, road)
                    no_both = self._match(f, score + f.pi - 1.30 * f.mu, road)
                    self.audit['cap_changes_same_state'] += int(not np.array_equal(chosen, no_cap))
                    self.audit['kit_changes_same_state'] += int(not np.array_equal(chosen, no_kit))
                    self.audit['either_changes_same_state'] += int(not np.array_equal(chosen, no_both))
                else:
                    reference = self._match(f, score, road)
                    self.audit['learned_changes_same_state'] += int(not np.array_equal(chosen, reference))
                    heavy_sub = (f.agent_class == 0) & (f.required > 0)
                    heavy_bogie = (f.agent_class == 0) & (f.required == 0)
                    added = np.setdiff1d(chosen, reference, assume_unique=True)
                    removed = np.setdiff1d(reference, chosen, assume_unique=True)
                    for kind, edges in (('heavy_substitutions', heavy_sub), ('heavy_bogies', heavy_bogie)):
                        self.audit[f'learned_added_{kind}_same_state'] += int(edges[added].sum())
                        self.audit[f'learned_removed_{kind}_same_state'] += int(edges[removed].sum())
            if self.collector is not None:
                self.collector(self, f, chosen, score, road)
        self._apply(f, chosen)

    def counterfactual(self, f, selected, wagon, cutoff):
        # Share immutable values and nominal route caches. All mutable execution state and
        # event arguments are copied together, preserving references to copied agents/jobs.
        saved = self.collector, self.explore, self.wall_ms
        self.collector, self.explore, self.wall_ms = None, None, []
        shared = (self.topology, self.topology.resources, self.workload, self.config, self.router,
                  self.geometry, self.branch_geometry, self.model, *CLASSES)
        try:
            memo = {id(obj): obj for obj in shared}
            memo[id(self.sequence)] = count(1 + max((seq for _, seq, _, _ in self.events), default=-1))
            fork = deepcopy(self, memo)
        finally:
            self.collector, self.explore, self.wall_ms = saved
        fork.is_fork = True
        fork.arm = OR
        copied_frame = replace(f, agents=[fork.agents[a.id] for a in f.agents],
                               jobs=[fork.pending[j.id] for j in f.jobs])
        fork._apply(copied_frame, selected)
        fork._settle()
        while fork.events and fork.events[0][0] <= cutoff and fork.wagons[wagon].joined_s() is None:
            fork.now = fork.events[0][0]
            fork._settle()
        joined = fork.wagons[wagon].joined_s()
        return (cutoff if joined is None else joined), joined is None

    def _result(self):
        result = super()._result()
        self._account(self.config.horizon_s)
        day = self.config.horizon_s
        queue_waits = [(j.assigned_s if j.assigned_s is not None else day) - j.released_s for j in self.jobs]
        result['liveness']['dispatch_starved_jobs'] = sum(x >= self.config.starvation_s for x in queue_waits)
        result['liveness']['dispatch_pending_at_horizon'] = len(self.pending)
        result['liveness']['transports_incomplete'] = sum(j.delivered_s is None for j in self.jobs)
        result['metrics'] = dict(self.heavy_seconds)
        result['metrics'].update(self.transport_counts)
        result['controllability'] = dict(self.audit)
        result['oracle_pipeline'] = dict(self.forecast_discrepancy)
        result['latency'] = {'wall_ms': self.wall_ms}
        return result
