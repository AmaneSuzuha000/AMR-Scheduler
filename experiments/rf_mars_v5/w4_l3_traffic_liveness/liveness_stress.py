"""Dense 100-AGV burst diagnostic with the same W4 road and process model."""

import random

from amr_sched.rf_mars.kitting_dag import BackgroundMove, Workload
from amr_sched.rf_mars.schema import BRANCHES
from learning import OOD
from traffic_model import TrafficSimulator


class DenseBurst(TrafficSimulator):
    def __init__(self, seed, variant, arm, weights):
        super().__init__('Workshop-F', 100, seed, variant=variant, arm=arm, weights=weights, horizon=10800)
        rng = random.Random(f'W4 dense cross-row {seed}')
        jobs = tuple(BackgroundMove(1000 + i, rng.randrange(120), BRANCHES[i % 4],
                                    (i // 4) % 3 != 0, rng.randrange(12)) for i in range(240))
        self.workload = Workload(self.workload.wagons, self.workload.background + jobs)
        for move in sorted(jobs, key=lambda item: (item.release_s, item.id)):
            self._at(move.release_s, self._background, move)
        self.peak_commitment = 0
        self.cross_class_peak = 0
        self.simultaneous_peak_s = None

    def _assign(self, agent, job):
        super()._assign(agent, job)
        self.peak_commitment = max(self.peak_commitment, len(self.agents) - len(self.idle))

    def _move(self, aid, step, new_steps=None):
        super()._move(aid, step, new_steps)
        if len(self.on_road) > self.cross_class_peak:
            self.cross_class_peak = len(self.on_road)
            self.simultaneous_peak_s = self.now


def stress_cases(weights):
    result = []
    for seed in OOD[:3]:
        variant = 1 + seed % 2
        for arm in ('PDG_Tarjan_DeadlockGuard', 'Guard_Unmetered', 'SharedField_RL03'):
            sim = DenseBurst(seed, variant, arm, weights.get(arm))
            data = sim.run()
            result.append({'split': 'OOD', 'workshop': 'Workshop-F', 'n': 100, 'seed': seed,
                           'capacity_variant': variant, 'horizon_s': sim.config.horizon_s, 'arm': arm,
                           'extra_background_in_first_120s': 240, 'peak_simultaneously_assigned': sim.peak_commitment,
                           'peak_simultaneously_on_road': sim.cross_class_peak,
                           'peak_on_road_at_s': sim.simultaneous_peak_s,
                           'distinct_agents_moved': data['traffic']['distinct_agents_moved'], 'safety': data['safety'],
                           'liveness': data['liveness'], 'system_kpis': data['system_kpis'],
                           'crossings_per_h': data['traffic']['corridor_net_throughput_per_h'],
                           'transports_delivered': data['traffic']['transports_delivered']})
    return result
