"""Equal-domain J-MULTI literature baselines for joint bay/AGV scheduling.

The genetic operators follow He et al. (2022) and Ren et al. (2021/2022),
while their chromosomes are decoded exclusively to ``DecisionVector`` and
scored by ``UnifiedShopModel``.  Consequently these are paper-derived
baselines, not independent reimplementations of either paper's simulator.
No ``assert`` statements are used for runtime validation (safe under -O).
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from random import Random
from time import perf_counter
from types import MappingProxyType
from typing import Mapping

from amr_sched.algorithms.incremental_shop_eval import LexObjective
from amr_sched.algorithms.unified_opt_kernel import (
    KernelSolution,
    UnifiedKernelConfig,
    _clears_hysteresis_margin,
)
from amr_sched.algorithms.unified_shop_model import (
    DecisionVector,
    ShopEvaluation,
    UnifiedShopModel,
)


def _metadata_entry(
    *,
    doi: str,
    citation: str,
    paper_defaults: Mapping[str, float | int],
    notes: str,
) -> Mapping[str, object]:
    return MappingProxyType({
        'doi': doi,
        'citation': citation,
        'track': 'J-MULTI',
        'equivalence_tier': 'FAITHFUL_PAPER_DERIVED',
        'paper_defaults': MappingProxyType(dict(paper_defaults)),
        'equal_domain_adaptation_notes': notes,
    })


EXTERNAL_JMULTI_BASELINES: Mapping[str, Mapping[str, object]] = MappingProxyType({
    'paper_derived_he2022_ma': _metadata_entry(
        doi='10.20965/jaciii.2022.p0974',
        citation=(
            'He, Y. et al. (2022). Memetic Algorithm for Dynamic Joint Flexible '
            'Job Shop Scheduling with Machines and Transportation Robots. '
            'Journal of Advanced Computational Intelligence and Intelligent '
            'Informatics, 26(6), 974-982.'
        ),
        paper_defaults={'pop_size': 60, 'crossover_prob': 0.95, 'mutation_prob': 0.05},
        notes=(
            'Tri-string POX/uniform/segment crossover, swap/resource mutation, '
            'binary tournament and elite VNS operate on movable causal bay and '
            'decision-transport genes. Locked/future nodes and exogenous release '
            'times remain in the shared decoder; LexObjective replaces makespan-only fitness.'
        ),
    ),
    'paper_derived_ren2022_gpso': _metadata_entry(
        doi='10.1080/00207543.2021.1968526',
        citation=(
            'Ren, W. et al. (2021/2022). Joint optimisation for dynamic flexible '
            'job-shop scheduling problem with transportation time and resource '
            'constraints. International Journal of Production Research. '
            'DOI: 10.1080/00207543.2021.1968526.'
        ),
        paper_defaults={
            'swarm_size': 100,
            'max_iterations': 200,
            'crossover_prob': 0.85,
            'mutation_prob': 0.10,
        },
        notes=(
            'Two-layer particles use pbest then gbest segment crossover with '
            'redundant/missing-gene adjustment and coupled two-position mutation. '
            'The public mutation default is 0.15 for the small online budget; '
            'the paper value remains recorded in paper_defaults. Shared decoding '
            'preserves causal locks, eligibility and the six-tier LexObjective.'
        ),
    ),
})

_Resource = str | int | None


@dataclass(frozen=True)
class _Chromosome:
    genes: tuple[str, ...]
    resources: tuple[_Resource, ...]


@dataclass(frozen=True)
class _Individual:
    chromosome: _Chromosome
    decision: DecisionVector
    evaluation: ShopEvaluation


class _Codec:
    """Two-layer unique-operation chromosome and strict DecisionVector decoder."""

    def __init__(self, model: UnifiedShopModel, cfg: UnifiedKernelConfig) -> None:
        self.model = model
        self.cfg = cfg
        snap = model.snapshot
        self.op_by_key = {
            op.op_key: op for op in snap.bay_ops if not op.locked and not op.is_future_recourse
        }
        self.leg_by_id = {leg.job_id: leg for leg in snap.decision_transports}
        self.locked_ops = {op.op_key: op for op in snap.bay_ops if op.locked}
        initial = model.initial_decision
        genes: list[str] = []
        resources: list[_Resource] = []
        for unit in sorted(initial.bay_queues):
            for op_key in initial.bay_queues[unit]:
                if op_key in self.op_by_key:
                    genes.append(f'b:{op_key}')
                    resources.append(initial.bay_assignments.get(op_key, unit))
        ordered_jobs = list(initial.transport_order)
        ordered_jobs.extend(
            sorted(jid for jid in self.leg_by_id if jid not in initial.transport_assignments)
        )
        for jid in dict.fromkeys(ordered_jobs):
            if jid in self.leg_by_id:
                genes.append(f't:{jid}')
                resources.append(initial.transport_assignments.get(jid))
        self.gene_order = tuple(genes)
        self.initial = self.repair(_Chromosome(self.gene_order, tuple(resources)))

    @staticmethod
    def _kind(gene: str) -> str:
        return gene[0]

    def positions(self, chromosome: _Chromosome, kinds: set[str]) -> list[int]:
        return [i for i, gene in enumerate(chromosome.genes) if self._kind(gene) in kinds]

    def enabled_kinds(self) -> set[str]:
        kinds: set[str] = set()
        if self.cfg.enable_bay_moves and self.op_by_key:
            kinds.add('b')
        if self.cfg.enable_transport_moves and self.leg_by_id:
            kinds.add('t')
        return kinds

    def repair(self, chromosome: _Chromosome) -> _Chromosome:
        """Restore the required permutation, resource eligibility and carrier matching."""
        required = set(self.gene_order)
        genes = list(chromosome.genes)
        resources = list(chromosome.resources)
        if len(resources) < len(genes):
            resources.extend([None] * (len(genes) - len(resources)))
        missing = [gene for gene in self.gene_order if gene not in genes]
        seen: set[str] = set()
        repaired_genes: list[str] = []
        repaired_resources: list[_Resource] = []
        for pos, gene in enumerate(genes):
            resource = resources[pos]
            if gene not in required or gene in seen:
                if not missing:
                    continue
                gene = missing.pop(0)
                resource = None
            seen.add(gene)
            repaired_genes.append(gene)
            repaired_resources.append(resource)
        for gene in self.gene_order:
            if gene not in seen:
                repaired_genes.append(gene)
                repaired_resources.append(None)

        used_agents: set[int] = set()
        for pos, gene in enumerate(repaired_genes):
            resource = repaired_resources[pos]
            if gene.startswith('b:'):
                op = self.op_by_key[gene[2:]]
                if resource not in op.compatible_bays:
                    resource = op.compatible_bays[0]
            else:
                jid = int(gene[2:])
                leg = self.leg_by_id[jid]
                eligible = [
                    aid for aid in leg.eligible_agents
                    if aid in self.model.snapshot.agent_available_s
                ]
                if resource not in eligible:
                    resource = None
                if isinstance(resource, int) and resource in used_agents:
                    resource = next((aid for aid in eligible if aid not in used_agents), None)
                if isinstance(resource, int):
                    used_agents.add(resource)
            repaired_resources[pos] = resource
        return _Chromosome(tuple(repaired_genes), tuple(repaired_resources))

    def decode(self, chromosome: _Chromosome) -> DecisionVector:
        chromosome = self.repair(chromosome)
        initial = self.model.initial_decision
        bay_queues = {
            # Retain locked operations AND immutable future-recourse queues verbatim.
            unit: [key for key in queue if key not in self.op_by_key]
            for unit, queue in initial.bay_queues.items()
        }
        bay_assignments = {
            key: op.locked_bay if op.locked_bay in op.compatible_bays else op.compatible_bays[0]
            for key, op in self.locked_ops.items()
            if not op.is_future_recourse
        }
        transport_assignments: dict[int, int] = {}
        transport_order: list[int] = []
        for gene, resource in zip(chromosome.genes, chromosome.resources, strict=True):
            if gene.startswith('b:'):
                op_key = gene[2:]
                if not isinstance(resource, str):
                    raise ValueError(f'Missing bay resource for {op_key}')
                bay_assignments[op_key] = resource
                bay_queues.setdefault(resource, []).append(op_key)
            elif isinstance(resource, int):
                jid = int(gene[2:])
                if jid in transport_assignments or resource in transport_assignments.values():
                    raise ValueError('Duplicate transport job or carrier after chromosome repair')
                transport_assignments[jid] = resource
                transport_order.append(jid)
        return DecisionVector(
            transport_assignments=MappingProxyType(transport_assignments),
            transport_order=tuple(transport_order),
            bay_assignments=MappingProxyType(bay_assignments),
            bay_queues=MappingProxyType({unit: tuple(q) for unit, q in bay_queues.items()}),
        )

    def randomized(self, rng: Random) -> _Chromosome:
        genes = list(self.initial.genes)
        resources = list(self.initial.resources)
        kinds = self.enabled_kinds()
        positions = self.positions(self.initial, kinds)
        shuffled = [(genes[i], resources[i]) for i in positions]
        rng.shuffle(shuffled)
        for i, (gene, resource) in zip(positions, shuffled, strict=True):
            genes[i], resources[i] = gene, resource
        candidate = self.repair(_Chromosome(tuple(genes), tuple(resources)))
        genes = list(candidate.genes)
        resources = list(candidate.resources)
        for pos in positions:
            if rng.random() < 0.65:
                resources[pos] = self.random_resource(genes[pos], resources[pos], rng)
        return self.repair(_Chromosome(tuple(genes), tuple(resources)))

    def random_resource(self, gene: str, current: _Resource, rng: Random) -> _Resource:
        if gene.startswith('b:'):
            choices: list[_Resource] = list(self.op_by_key[gene[2:]].compatible_bays)
        else:
            leg = self.leg_by_id[int(gene[2:])]
            choices = [
                aid for aid in leg.eligible_agents
                if aid in self.model.snapshot.agent_available_s
            ]
            choices.append(None)
        alternatives = [choice for choice in choices if choice != current]
        return rng.choice(alternatives or choices)


class _Run:
    def __init__(self, model: UnifiedShopModel, cfg: UnifiedKernelConfig, seed_salt: int) -> None:
        self.model = model
        self.cfg = cfg
        self.started = perf_counter()
        self.rng = Random(cfg.seed ^ seed_salt)
        self.codec = _Codec(model, cfg)
        self.initial_decision = model.initial_decision
        self.initial_evaluation = model.evaluate_decision(self.initial_decision)
        self.best_decision = self.initial_decision
        self.best_evaluation = self.initial_evaluation
        self.evals_used = 1
        self.bay_moves_accepted = 0
        self.transport_moves_accepted = 0
        self.trace: list[tuple[float, LexObjective]] = [(
            (perf_counter() - self.started) * 1000.0,
            self.initial_evaluation.lex_objective,
        )]

    def can_evaluate(self) -> bool:
        if self.evals_used >= self.cfg.max_evals:
            return False
        if self.cfg.deterministic_budget:
            return True
        return (perf_counter() - self.started) * 1000.0 < self.cfg.budget_ms

    def evaluate(self, chromosome: _Chromosome) -> _Individual:
        if not self.can_evaluate():
            raise ValueError('Candidate evaluation attempted after the configured budget')
        decision = self.codec.decode(chromosome)
        evaluation = self.model.evaluate_decision(decision)
        self.evals_used += 1
        return _Individual(self.codec.repair(chromosome), decision, evaluation)

    def consider(self, candidate: _Individual) -> bool:
        ev = candidate.evaluation
        if not ev.feasible or not ev.lex_objective < self.best_evaluation.lex_objective:
            return False
        if not _clears_hysteresis_margin(
            ev.lex_objective,
            self.initial_evaluation.lex_objective,
            self.cfg.accept_margin_s,
        ):
            return False
        old = self.best_decision
        new = candidate.decision
        if old.bay_assignments != new.bay_assignments or old.bay_queues != new.bay_queues:
            self.bay_moves_accepted += 1
        if (
            old.transport_assignments != new.transport_assignments
            or old.transport_order != new.transport_order
        ):
            self.transport_moves_accepted += 1
        self.best_decision = new
        self.best_evaluation = ev
        self.trace.append(((perf_counter() - self.started) * 1000.0, ev.lex_objective))
        return True

    def finish(self, solver: str, init_done: float) -> KernelSolution:
        reference_fn = getattr(self.model, 'full_evaluate_reference', None)
        checked = reference_fn(self.best_decision) if callable(reference_fn) else self.best_evaluation
        if (
            checked.feasible != self.best_evaluation.feasible
            or checked.lex_objective != self.best_evaluation.lex_objective
        ):
            raise ValueError(
                f'{solver} objective drift: {checked.lex_objective} != '
                f'{self.best_evaluation.lex_objective}'
            )
        ended = perf_counter()
        return KernelSolution(
            solver=solver,
            decision=self.best_decision,
            evaluation=checked,
            initial_evaluation=self.initial_evaluation,
            improved=checked.lex_objective < self.initial_evaluation.lex_objective,
            evals_used=self.evals_used,
            bay_moves_accepted=self.bay_moves_accepted,
            transport_moves_accepted=self.transport_moves_accepted,
            init_ms=(init_done - self.started) * 1000.0,
            search_ms=(ended - init_done) * 1000.0,
            total_ms=(ended - self.started) * 1000.0,
            status='FEASIBLE' if checked.feasible else 'FALLBACK',
            anytime_trace=tuple(self.trace),
        )


def _validate(cfg: UnifiedKernelConfig, probability: float, name: str, size: int | None) -> None:
    if cfg.max_evals < 1:
        raise ValueError('max_evals must be at least one for the mandatory warm-start evaluation')
    if not isfinite(cfg.budget_ms) or cfg.budget_ms < 0.0:
        raise ValueError('budget_ms must be finite and non-negative')
    if not isfinite(probability) or not 0.0 <= probability <= 1.0:
        raise ValueError(f'{name} must be finite and in [0, 1]')
    if size is not None and size < 1:
        raise ValueError('Population/swarm size must be positive')


def _effective_size(requested: int, max_evals: int) -> int:
    # Small online budgets still get initialization, several generations and VNS;
    # large deterministic budgets can use the full paper population/swarm size.
    return max(1, min(requested, max(4, max_evals // 8)))


def _warm_individual(run: _Run) -> _Individual:
    decision = run.codec.decode(run.codec.initial)
    if decision == run.initial_decision:
        return _Individual(run.codec.initial, decision, run.initial_evaluation)
    warm = run.evaluate(run.codec.initial)
    initial_agents = list(run.initial_decision.transport_assignments.values())
    initial_jobs = list(run.initial_decision.transport_order)
    if len(initial_agents) != len(set(initial_agents)) or len(initial_jobs) != len(set(initial_jobs)):
        # The shared greedy initializer may stack jobs when the fleet is scarce.
        # Keep its evaluation as initial_evaluation, but never return that invalid matching.
        run.best_decision = warm.decision
        run.best_evaluation = warm.evaluation
        run.trace = [((perf_counter() - run.started) * 1000.0, warm.evaluation.lex_objective)]
    return warm


def _tournament(population: list[_Individual], rng: Random) -> _Individual:
    first, second = rng.sample(population, k=2)
    return first if first.evaluation.lex_objective <= second.evaluation.lex_objective else second


def _pox(
    codec: _Codec,
    first: _Chromosome,
    second: _Chromosome,
    kinds: set[str],
    rng: Random,
) -> _Chromosome:
    positions = codec.positions(first, kinds)
    if len(positions) < 2:
        return first
    keep = {first.genes[i] for i in positions if rng.random() < 0.5}
    if not keep:
        keep.add(first.genes[rng.choice(positions)])
    genes = list(first.genes)
    resources = list(first.resources)
    fill_positions: list[int] = []
    for i in positions:
        if first.genes[i] not in keep:
            fill_positions.append(i)
    donors = [
        (second.genes[i], second.resources[i])
        for i in codec.positions(second, kinds)
        if second.genes[i] not in keep
    ]
    for i, (gene, resource) in zip(fill_positions, donors, strict=True):
        genes[i], resources[i] = gene, resource
    return codec.repair(_Chromosome(tuple(genes), tuple(resources)))


def _he_crossover(
    codec: _Codec,
    first: _Chromosome,
    second: _Chromosome,
    *,
    second_stage: bool,
    rng: Random,
) -> _Chromosome:
    enabled = codec.enabled_kinds()
    kinds = enabled if second_stage else ({'b'} & enabled)
    child = _pox(codec, first, second, kinds, rng)
    genes = list(child.genes)
    resources = list(child.resources)
    if second_stage:
        bay_positions = codec.positions(child, {'b'} & enabled)
        if bay_positions:
            lo = rng.randrange(len(bay_positions))
            hi = rng.randrange(lo, len(bay_positions))
            for index in bay_positions[lo:hi + 1]:
                donor_resource = second.resources[index]
                if donor_resource in codec.op_by_key[genes[index][2:]].compatible_bays:
                    resources[index] = donor_resource
    else:
        first_by_gene = dict(zip(first.genes, first.resources, strict=True))
        second_by_gene = dict(zip(second.genes, second.resources, strict=True))
        for index in codec.positions(child, enabled):
            donor = second_by_gene if rng.random() < 0.5 else first_by_gene
            resources[index] = donor[genes[index]]
    return codec.repair(_Chromosome(tuple(genes), tuple(resources)))


def _swap_mutation(codec: _Codec, chromosome: _Chromosome, rng: Random) -> _Chromosome:
    enabled = codec.enabled_kinds()
    mutable = [kind for kind in enabled if len(codec.positions(chromosome, {kind})) >= 2]
    genes = list(chromosome.genes)
    resources = list(chromosome.resources)
    if mutable:
        positions = codec.positions(chromosome, {rng.choice(mutable)})
        left, right = rng.sample(positions, k=2)
        genes[left], genes[right] = genes[right], genes[left]
        resources[left], resources[right] = resources[right], resources[left]
    positions = codec.positions(chromosome, enabled)
    if positions:
        pos = rng.choice(positions)
        resources[pos] = codec.random_resource(genes[pos], resources[pos], rng)
    return codec.repair(_Chromosome(tuple(genes), tuple(resources)))


def _vns_neighbor(codec: _Codec, chromosome: _Chromosome, neighborhood: int, rng: Random) -> _Chromosome:
    enabled = codec.enabled_kinds()
    kinds = [kind for kind in enabled if codec.positions(chromosome, {kind})]
    if not kinds:
        return chromosome
    kind = rng.choice(kinds)
    positions = codec.positions(chromosome, {kind})
    genes = list(chromosome.genes)
    resources = list(chromosome.resources)
    if neighborhood < 3 and len(positions) >= 2:
        left, right = sorted(rng.sample(positions, k=2))
        if neighborhood == 0:  # relocation
            gene, resource = genes.pop(left), resources.pop(left)
            insert_at = right if right < len(genes) else len(genes)
            genes.insert(insert_at, gene)
            resources.insert(insert_at, resource)
        elif neighborhood == 1:  # exchange
            genes[left], genes[right] = genes[right], genes[left]
            resources[left], resources[right] = resources[right], resources[left]
        else:  # 2-opt
            genes[left:right + 1] = reversed(genes[left:right + 1])
            resources[left:right + 1] = reversed(resources[left:right + 1])
    else:
        pos = rng.choice(positions)
        resources[pos] = codec.random_resource(genes[pos], resources[pos], rng)
    return codec.repair(_Chromosome(tuple(genes), tuple(resources)))


def solve_he2022_ma(
    model: UnifiedShopModel,
    cfg: UnifiedKernelConfig | None = None,
    *,
    pop_size: int | None = None,
    crossover_prob: float = 0.95,
    mutation_prob: float = 0.05,
) -> KernelSolution:
    """He et al. tri-string memetic algorithm on the exact unified shop domain."""
    cfg = cfg or UnifiedKernelConfig()
    _validate(cfg, crossover_prob, 'crossover_prob', pop_size)
    _validate(cfg, mutation_prob, 'mutation_prob', None)
    run = _Run(model, cfg, 0x4A11)
    init_done = perf_counter()
    warm = _warm_individual(run)
    run.consider(warm)
    size = _effective_size(pop_size or 60, cfg.max_evals)
    population = [warm]
    while len(population) < size and run.can_evaluate():
        individual = run.evaluate(run.codec.randomized(run.rng))
        population.append(individual)
        run.consider(individual)
    if len(population) < 2 or not run.codec.enabled_kinds():
        return run.finish('paper_derived_he2022_ma', init_done)

    generation = 0
    while run.can_evaluate():
        second_stage = run.evals_used >= max(2, cfg.max_evals // 2)
        if not cfg.deterministic_budget:
            second_stage = second_stage or (
                (perf_counter() - run.started) * 1000.0 >= 0.5 * cfg.budget_ms
            )
        offspring: list[_Individual] = []
        for _ in range(size):
            if not run.can_evaluate():
                break
            first = _tournament(population, run.rng).chromosome
            second = _tournament(population, run.rng).chromosome
            child = first
            if run.rng.random() < crossover_prob:
                child = _he_crossover(
                    run.codec, first, second, second_stage=second_stage, rng=run.rng
                )
            if run.rng.random() < mutation_prob:
                child = _swap_mutation(run.codec, child, run.rng)
            individual = run.evaluate(child)
            offspring.append(individual)
            run.consider(individual)
        if not offspring:
            break

        combined = population + offspring
        elite = min(combined, key=lambda item: item.evaluation.lex_objective)
        next_population = [elite]
        while len(next_population) < size:
            next_population.append(_tournament(combined, run.rng))
        population = next_population

        current = elite
        for neighborhood in range(4):
            if not run.can_evaluate():
                break
            child = _vns_neighbor(run.codec, current.chromosome, neighborhood % 4, run.rng)
            individual = run.evaluate(child)
            run.consider(individual)
            if individual.evaluation.lex_objective < current.evaluation.lex_objective:
                current = individual
        generation += 1
        if generation >= cfg.max_evals:  # defensive deterministic iteration ceiling
            break
    return run.finish('paper_derived_he2022_ma', init_done)


def _segment_crossover(
    codec: _Codec,
    current: _Chromosome,
    guide: _Chromosome,
    rng: Random,
) -> _Chromosome:
    positions = codec.positions(current, codec.enabled_kinds())
    if len(positions) < 2:
        return current
    left = rng.randrange(len(positions) - 1)
    right = rng.randrange(left + 1, len(positions))
    changed = set(positions[left:right + 1])
    genes = list(current.genes)
    resources = list(current.resources)
    for pos in changed:
        genes[pos], resources[pos] = guide.genes[pos], guide.resources[pos]

    # Ren's adjustment: replace redundant entries outside the segment by missing entries.
    missing = [gene for gene in codec.gene_order if gene not in genes]
    for pos, gene in enumerate(list(genes)):
        if pos in changed or not missing:
            continue
        if genes.count(gene) > 1:
            replacement = missing.pop(0)
            genes[pos] = replacement
            donor_pos = current.genes.index(replacement)
            resources[pos] = current.resources[donor_pos]
    return codec.repair(_Chromosome(tuple(genes), tuple(resources)))


def _coupled_mutation(codec: _Codec, chromosome: _Chromosome, rng: Random) -> _Chromosome:
    positions = codec.positions(chromosome, codec.enabled_kinds())
    if len(positions) < 2:
        return chromosome
    left, right = rng.sample(positions, k=2)
    genes = list(chromosome.genes)
    resources = list(chromosome.resources)
    genes[left], genes[right] = genes[right], genes[left]
    resources[left], resources[right] = resources[right], resources[left]
    if rng.random() < 0.5:
        pos = rng.choice(positions)
        resources[pos] = codec.random_resource(genes[pos], resources[pos], rng)
    return codec.repair(_Chromosome(tuple(genes), tuple(resources)))


@dataclass
class _Particle:
    current: _Individual
    pbest: _Individual


def solve_ren2022_gpso(
    model: UnifiedShopModel,
    cfg: UnifiedKernelConfig | None = None,
    *,
    swarm_size: int | None = None,
    pbest_crossover_prob: float = 0.85,
    gbest_crossover_prob: float = 0.85,
    mutation_prob: float = 0.15,
) -> KernelSolution:
    """Ren et al. two-layer genetic PSO on the exact unified shop domain."""
    cfg = cfg or UnifiedKernelConfig()
    _validate(cfg, pbest_crossover_prob, 'pbest_crossover_prob', swarm_size)
    _validate(cfg, gbest_crossover_prob, 'gbest_crossover_prob', None)
    _validate(cfg, mutation_prob, 'mutation_prob', None)
    run = _Run(model, cfg, 0x52534F)
    init_done = perf_counter()
    warm = _warm_individual(run)
    run.consider(warm)
    size = _effective_size(swarm_size or 100, cfg.max_evals)
    particles = [_Particle(warm, warm)]
    while len(particles) < size and run.can_evaluate():
        individual = run.evaluate(run.codec.randomized(run.rng))
        particles.append(_Particle(individual, individual))
        run.consider(individual)
    if not particles or not run.codec.enabled_kinds():
        return run.finish('paper_derived_ren2022_gpso', init_done)

    iterations = 0
    while run.can_evaluate():
        gbest = min(particles, key=lambda particle: particle.pbest.evaluation.lex_objective).pbest
        evaluated_any = False
        for particle in particles:
            if not run.can_evaluate():
                break
            chromosome = particle.current.chromosome
            if run.rng.random() < pbest_crossover_prob:
                chromosome = _segment_crossover(
                    run.codec, chromosome, particle.pbest.chromosome, run.rng
                )
            if run.rng.random() < gbest_crossover_prob:
                chromosome = _segment_crossover(
                    run.codec, chromosome, gbest.chromosome, run.rng
                )
            if run.rng.random() < mutation_prob:
                chromosome = _coupled_mutation(run.codec, chromosome, run.rng)
            individual = run.evaluate(chromosome)
            evaluated_any = True
            particle.current = individual
            if individual.evaluation.lex_objective < particle.pbest.evaluation.lex_objective:
                particle.pbest = individual
            run.consider(individual)
        iterations += 1
        if not evaluated_any or iterations >= cfg.max_evals:
            break
    return run.finish('paper_derived_ren2022_gpso', init_done)


__all__ = [
    'EXTERNAL_JMULTI_BASELINES',
    'solve_he2022_ma',
    'solve_ren2022_gpso',
]
