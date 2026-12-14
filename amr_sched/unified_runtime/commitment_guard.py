"""Commitment tiers and RCDR admission for live RF-MARS transport reassignment."""

from collections import Counter
from dataclasses import asdict, dataclass
from math import isfinite

from amr_sched.cvcr.commitment import (
    TIER_CONDITIONAL, TIER_EXECUTING_HARD, TIER_IRREVOCABLE, TIER_SOFT, TIER_UNCOMMITTED,
)


@dataclass(frozen=True)
class CommitmentPolicyConfig:
    enable_preempt_unpicked: bool = False
    lambda_change_s: float = 180.0
    cooldown_s: float = 300.0
    max_preemptions_per_job: int = 2
    min_urgency_gain_s: float = 240.0

    def __post_init__(self):
        if (any(not isfinite(s) or s < 0 for s in (self.lambda_change_s, self.cooldown_s, self.min_urgency_gain_s))
                or type(self.max_preemptions_per_job) is not int or self.max_preemptions_per_job < 0):
            raise ValueError('Commitment policy limits must be finite and nonnegative')


@dataclass
class CommitmentAudit:
    preempt_attempts: int = 0
    preempt_accepted: int = 0
    preempt_rejected_hard_tier: int = 0
    preempt_rejected_cooldown: int = 0
    preempt_rejected_max_preemptions: int = 0
    preempt_rejected_urgency_gain: int = 0
    preempt_rejected_ineligible: int = 0
    preempt_rollbacks: int = 0
    preempt_churn_cost_s: float = 0.0
    material_preemption_loss: int = 0
    hard_tier_preempt_violations: int = 0


class CommitmentGuard:
    def __init__(self, config: CommitmentPolicyConfig = CommitmentPolicyConfig()):
        self.config = config
        self.audit = CommitmentAudit()
        self._last_job_preemption = {}
        self._last_carrier_preemption = {}
        self._preemptions = Counter()

    @staticmethod
    def job_tier(engine, job, agent=None) -> str:
        if job.delivered_s is not None:
            return TIER_IRREVOCABLE
        if (job.id in engine.tour_departures or job.picked_s is not None
                or job.loading_started_s is not None or job.id in engine._custody_pickup_receipts
                or (engine._has_pickup_receipt is not None and engine._has_pickup_receipt(job))):
            return TIER_EXECUTING_HARD
        if agent is None and job.agent is not None:
            agent = engine.agents[job.agent]
        return TIER_SOFT if agent is not None and agent.job is job else TIER_UNCOMMITTED

    @staticmethod
    def operation_tier(engine, wagon_id: int, stage: str) -> str:
        wagon = engine.wagons[wagon_id]
        if any(w == wagon_id and op == stage and end <= engine.now
               for w, op, _, _, end in engine.process_intervals):
            return TIER_IRREVOCABLE
        if ((wagon_id, stage) in engine._op_start_s
                or (stage == 'wheelset' and wagon_id in engine._coupled_wheelsets)):
            return TIER_EXECUTING_HARD
        if stage == 'assembly':
            # A nested wheelset joins bogie reassembly before the bogie returns.
            ready = all(branch.returned_s is not None for branch in wagon.branches.values())
        elif stage in {'bogie_core', 'bogie_reassemble'}:
            done = engine._bogie_phase_done.get(wagon_id, set())
            required = {'teardown_done'} if stage == 'bogie_core' else {'core_done', 'wheelset_returned'}
            ready = required <= done
        elif stage == 'disassembly':
            ready = True
        elif stage == 'bogie' and engine.process_topology_mode == 'nested_blocks':
            phases = engine._bogie_phase_done.get(wagon_id, set())
            if wagon.branches['bogie'].service_end_s is not None:
                return TIER_IRREVOCABLE
            if any((wagon_id, sub) in engine._op_start_s
                   for sub in ('bogie_disassemble', 'bogie_core', 'bogie_reassemble')):
                return TIER_EXECUTING_HARD
            if 'core_done' in phases and 'wheelset_returned' not in phases:
                return TIER_CONDITIONAL
            ready = any(j.wagon == wagon_id and j.component == 'bogie' and j.phase == 'outbound'
                        and j.delivered_s is not None for j in engine.jobs)
        else:
            branch = 'bogie' if stage == 'bogie_disassemble' else stage
            ready = any(j.wagon == wagon_id and j.component == branch and j.delivered_s is not None
                        and j.phase in {'outbound', 'nested_outbound'} for j in engine.jobs)
        return TIER_UNCOMMITTED if ready else TIER_CONDITIONAL

    def permits(self, engine, agent, old, new) -> bool:
        self.audit.preempt_attempts += 1
        if old is None:
            self.audit.preempt_rejected_ineligible += 1
            return False
        tier = self.job_tier(engine, old, agent)
        if tier in {TIER_IRREVOCABLE, TIER_EXECUTING_HARD}:
            self.audit.preempt_rejected_hard_tier += 1
            return False
        if (not self.config.enable_preempt_unpicked or tier != TIER_SOFT or new is old
                or engine.pending.get(new.id) is not new or self.job_tier(engine, new) != TIER_UNCOMMITTED
                or agent.id in engine._fleet_unavailable or agent.id in engine.idle
                or not agent.vehicle.permits(new.component, new.payload)):
            self.audit.preempt_rejected_ineligible += 1
            return False
        now = engine.now
        last = max(self._last_carrier_preemption.get(agent.id, -float('inf')),
                   self._last_job_preemption.get(old.id, -float('inf')),
                   self._last_job_preemption.get(new.id, -float('inf')))
        if now - last < self.config.cooldown_s:
            self.audit.preempt_rejected_cooldown += 1
            return False
        if self._preemptions[old.id] >= self.config.max_preemptions_per_job:
            self.audit.preempt_rejected_max_preemptions += 1
            return False
        if self.urgency_gain_s(old, new) < self.config.min_urgency_gain_s + self.config.lambda_change_s:
            self.audit.preempt_rejected_urgency_gain += 1
            return False
        return True

    def urgency_gain_s(self, old, new):
        return old.due_s - new.due_s

    def accepted(self, now, agent, old, new):
        self._last_carrier_preemption[agent.id] = now
        self._last_job_preemption.update({old.id: now, new.id: now})
        self._preemptions[old.id] += 1
        self.audit.preempt_accepted += 1
        self.audit.preempt_churn_cost_s += self.config.lambda_change_s

    def snapshot(self):
        return {**asdict(self.audit), 'policy': asdict(self.config)}
