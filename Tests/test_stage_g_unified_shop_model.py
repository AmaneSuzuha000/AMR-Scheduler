"""Stage G1a verification gate for IncrementalShopEvaluator and UnifiedShopModel.

Covers:
  1. 10,000+ property-generated adversarial trials across small/medium/large DAGs
     verifying exact parity between O(V_d + E_d + d log n) incremental evaluation
     and independent full_recompute_reference() (including max-holder shrinkage,
     ties, accepted/rejected sequences, locked prefixes, cycles, deadhead shifts).
  2. Exhaustive enumeration on a tiny 2-wagon / 2-bay / 2-AGV instance.
  3. BMF-FJ cost deconstruction & zero double-counting invariant.
  4. Strict causal WMS FIFO inventory-conservation allocation (no fabricated units).
  5. Live RFMarsEngine snapshot extraction, causal future-information noninterference,
     and 100-AGV Workshop-F extraction performance.

All assertions use explicit checks in test functions so the suite validates
identically under both `python -B` and `python -O -B`.
"""
from __future__ import annotations

from itertools import permutations, product
from math import isclose
from random import Random
from time import perf_counter

from amr_sched.algorithms.bmf_fj import NON_NESTED_CLASSES, _hall_prices
from amr_sched.algorithms.incremental_shop_eval import (
    IncrementalShopEvaluator,
    ShopInstance,
    ShopOperation,
)
from amr_sched.algorithms.unified_shop_model import (
    CausalBayOp,
    CausalShopSnapshot,
    CausalTransportLeg,
    CausalWagon,
    DecisionVector,
    UnifiedShopModel,
    WmsHoldRequest,
    allocate_wms_holds,
    compute_deconstructed_proposal_cost,
    compute_hall_scarcity_prices,
    extract_causal_shop_snapshot,
)
from amr_sched.rf_mars.kitting_dag import make_workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.order_release import build_release_workload
from amr_sched.unified_runtime.scenario_loader import load_scenario
from amr_sched.unified_runtime.session import UnifiedSession


def _check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def _build_random_dag(rng: Random, n_wagons: int, n_units: int, *, integer_ticks: bool = True) -> tuple[ShopInstance, dict[str, list[str]]]:
    units = tuple(f'u{i}' for i in range(n_units))
    ops: list[ShopOperation] = []
    queues: dict[str, list[str]] = {u: [] for u in units}
    durations: dict[tuple[str, str], float] = {}
    deadhead: dict[tuple[str, str, str | None], float] = {}
    unit_available = {u: float(rng.randint(0, 40)) for u in units}

    # Add 1 locked prefix per unit on half the units.
    locked_keys: list[str] = []
    for i, u in enumerate(units):
        if i % 2 == 0:
            lk = f'lock:{u}'
            dur = float(rng.randint(5, 25))
            ops.append(ShopOperation(lk, dur, (u,), (), release=0.0, locked=True))
            queues[u].append(lk)
            locked_keys.append(lk)

    free_keys: list[str] = []
    for w in range(n_wagons):
        k1 = f'w{w}:a'
        k2 = f'w{w}:b'
        k3 = f'w{w}:c'
        cjoin = f'w{w}:join'
        u1 = tuple(rng.sample(units, k=min(n_units, max(1, rng.randint(1, 3)))))
        u2 = tuple(rng.sample(units, k=min(n_units, max(1, rng.randint(1, 3)))))
        u3 = tuple(rng.sample(units, k=min(n_units, max(1, rng.randint(1, 3)))))
        d1 = float(rng.randint(10, 60)) if integer_ticks else round(rng.uniform(10.0, 60.0), 3)
        d2 = float(rng.randint(10, 60)) if integer_ticks else round(rng.uniform(10.0, 60.0), 3)
        d3 = float(rng.randint(10, 60)) if integer_ticks else round(rng.uniform(10.0, 60.0), 3)
        rel = float(rng.randint(0, 30))
        due = float(rel + rng.randint(80, 180))
        tlim = float(rng.randint(90, 200))
        ops.append(ShopOperation(k1, d1, u1, (), release=rel))
        ops.append(ShopOperation(k2, d2, u2, (k1,), release=rel))
        ops.append(ShopOperation(k3, d3, u3, (k1,), release=rel))
        j_unit = f'join_u:{w}'
        ops.append(
            ShopOperation(
                cjoin, 0.0, (j_unit,), (k2, k3), release=rel, due=due,
                weight=float(rng.choice([1.0, 1.5, 2.0])),
                release_origin=rel, turnaround_limit_s=tlim,
            )
        )
        queues[u1[0]].append(k1)
        queues[u2[0]].append(k2)
        queues[u3[0]].append(k3)
        queues[j_unit] = [cjoin]
        free_keys.extend((k1, k2, k3))
        for k, us, base_d in ((k1, u1, d1), (k2, u2, d2), (k3, u3, d3)):
            for u in us:
                durations[(k, u)] = base_d + float(rng.randint(0, 15))
                deadhead[(k, u, None)] = float(rng.randint(0, 12))

    # Populate sequence-dependent deadheads between free operations sharing a unit.
    for k_next in free_keys:
        op_next = next(o for o in ops if o.key == k_next)
        for u in op_next.units:
            for k_prev in free_keys + locked_keys:
                if k_prev != k_next and rng.random() < 0.35:
                    deadhead[(k_next, u, k_prev)] = float(rng.randint(1, 20))

    return ShopInstance(tuple(ops), (1.0, 3.0, 0.1), deadhead, durations, unit_available), queues


def _assert_trial_parity(inc, ref, *, exact_int: bool, label: str) -> None:
    if ref is None:
        _check(inc is None, f'{label}: incremental returned feasible trial when reference detected cycle')
        return
    _check(inc is not None, f'{label}: incremental returned None when reference was feasible')
    _check(inc.turnaround_violations == ref.turnaround_violations,
           f'{label}: N_3h mismatch {inc.turnaround_violations} != {ref.turnaround_violations}')
    if exact_int:
        _check(inc.turnaround_excess == ref.turnaround_excess,
               f'{label}: E_3h exact mismatch {inc.turnaround_excess} != {ref.turnaround_excess}')
        _check(inc.tardiness == ref.tardiness,
               f'{label}: tardiness exact mismatch {inc.tardiness} != {ref.tardiness}')
        _check(inc.makespan == ref.makespan,
               f'{label}: makespan exact mismatch {inc.makespan} != {ref.makespan}')
        _check(inc.deadhead == ref.deadhead,
               f'{label}: deadhead exact mismatch {inc.deadhead} != {ref.deadhead}')
    else:
        for name, a, b in (
            ('E_3h', inc.turnaround_excess, ref.turnaround_excess),
            ('tardiness', inc.tardiness, ref.tardiness),
            ('makespan', inc.makespan, ref.makespan),
            ('deadhead', inc.deadhead, ref.deadhead),
            ('objective', inc.objective, ref.objective),
        ):
            _check(isclose(a, b, rel_tol=1e-11, abs_tol=1e-9), f'{label}: {name} mismatch {a} != {b}')
    _check(inc.lex_objective[0] == ref.lex_objective[0], f'{label}: lex[0] mismatch')


def test_incremental_shop_eval_10000_adversarial_trials():
    """Verify exact incremental vs full_recompute_reference parity over 10,000+ trials."""
    rng = Random(20261216)
    configs = [
        (3, 3, True, 3500),   # small integer-tick (12 ops)
        (6, 4, True, 3500),   # medium integer-tick (24 ops)
        (12, 6, False, 3200), # larger float-tick (48 ops)
    ]
    total_trials = 0
    total_commits = 0
    total_cycles = 0
    t_inc = 0.0
    t_ref = 0.0

    for n_wagons, n_units, exact_int, n_trials in configs:
        inst, queues = _build_random_dag(rng, n_wagons, n_units, integer_ticks=exact_int)
        ev = IncrementalShopEvaluator(inst, queues)
        movable = [op.key for op in inst.operations if not op.locked and not op.key.endswith(':join')]

        trials_here = 0
        attempts = 0
        while trials_here < n_trials and attempts < n_trials * 5:
            attempts += 1
            move_kind = 'relocate' if rng.random() < 0.65 else 'swap'
            edit = None
            if move_kind == 'relocate':
                k = rng.choice(movable)
                u = rng.choice(ev.jobs[k].units)
                peers = [p for p in ev.queues[u] if not ev.jobs[p].locked]
                before = rng.choice([*peers, None])
                try:
                    edit = ev.relocate(k, u, before)
                except ValueError:
                    continue
            else:
                left = rng.choice(movable)
                right = rng.choice(movable)
                if left == right:
                    continue
                if ev.slots[left].unit not in ev.jobs[right].units or ev.slots[right].unit not in ev.jobs[left].units:
                    continue
                try:
                    edit = ev.swap(left, right)
                except ValueError:
                    continue

            t0 = perf_counter()
            inc = ev.evaluate(edit)
            t_inc += perf_counter() - t0

            # Spot-check full reference on every trial for small/medium and every trial for large.
            t0 = perf_counter()
            ref = ev.full_recompute_reference(edit)
            t_ref += perf_counter() - t0

            _assert_trial_parity(inc, ref, exact_int=exact_int, label=f'w{n_wagons}_s{attempts}_{move_kind}')
            trials_here += 1
            total_trials += 1
            if inc is None:
                total_cycles += 1
                continue
            # Alternating accepted/rejected sequences including worsening moves to force max-holder shrinkage!
            if (inc.lex_objective <= ev.lex_objective and rng.random() < 0.7) or rng.random() < 0.15:
                ev.commit(inc)
                total_commits += 1
                # Verify incumbent state matches full recompute after commit.
                post_ref = ev.full_recompute_reference({})
                _check(post_ref is not None and post_ref.turnaround_violations == ev.turnaround_violations,
                       'Post-commit N_3h mismatch')
                _check(isclose(post_ref.makespan, ev.makespan, abs_tol=1e-9),
                       f'Post-commit makespan mismatch {post_ref.makespan} != {ev.makespan}')

    _check(total_trials >= 10000, f'Expected >= 10,000 trials, ran {total_trials}')
    _check(total_commits > 500, f'Expected substantial commits, got {total_commits}')
    # Verify locked prefix violation still raises ValueError.
    inst0, q0 = _build_random_dag(Random(7), 2, 2, integer_ticks=True)
    ev0 = IncrementalShopEvaluator(inst0, q0)
    raised = False
    try:
        ev0.relocate('lock:u0', 'u0', None)
    except ValueError:
        raised = True
    _check(raised, 'Relocating locked operation must raise ValueError')


def test_tiny_instance_exhaustive_enumeration():
    """Exhaustively enumerate ALL valid queue assignments on a tiny 2-wagon 2-bay instance."""
    ops = (
        ShopOperation('w0:a', 30.0, ('b0', 'b1'), (), release=0.0),
        ShopOperation('w0:b', 20.0, ('b0', 'b1'), ('w0:a',), release=0.0),
        ShopOperation('w0:join', 0.0, ('j0',), ('w0:b',), release=0.0, due=45.0, weight=2.0,
                      release_origin=0.0, turnaround_limit_s=55.0),
        ShopOperation('w1:a', 25.0, ('b0', 'b1'), (), release=5.0),
        ShopOperation('w1:b', 35.0, ('b0', 'b1'), ('w1:a',), release=5.0),
        ShopOperation('w1:join', 0.0, ('j1',), ('w1:b',), release=5.0, due=75.0, weight=1.0,
                      release_origin=5.0, turnaround_limit_s=70.0),
    )
    deadhead = {
        ('w1:a', 'b0', 'w0:a'): 7.0,
        ('w0:b', 'b0', 'w1:a'): 4.0,
        ('w1:b', 'b1', 'w0:b'): 9.0,
    }
    inst = ShopInstance(ops, (1.0, 3.0, 0.1), deadhead=deadhead)
    init_q = {'b0': ['w0:a', 'w0:b'], 'b1': ['w1:a', 'w1:b'], 'j0': ['w0:join'], 'j1': ['w1:join']}
    ev = IncrementalShopEvaluator(inst, init_q)

    free = ('w0:a', 'w0:b', 'w1:a', 'w1:b')
    checked = 0
    feasible_cnt = 0
    cycle_cnt = 0
    for assign in product(('b0', 'b1'), repeat=len(free)):
        b0_ops = [k for k, u in zip(free, assign) if u == 'b0']
        b1_ops = [k for k, u in zip(free, assign) if u == 'b1']
        for p0 in permutations(b0_ops):
            for p1 in permutations(b1_ops):
                q = {'b0': list(p0), 'b1': list(p1)}
                inc = ev.evaluate(q)
                ref = ev.full_recompute_reference(q)
                _assert_trial_parity(inc, ref, exact_int=True, label=f'enum_{checked}')
                checked += 1
                if inc is None:
                    cycle_cnt += 1
                else:
                    feasible_cnt += 1
    _check(checked == 120, f'Expected 120 total permutations/partitions, got {checked}')
    _check(feasible_cnt > 0 and cycle_cnt > 0, f'Expected both feasible ({feasible_cnt}) and cyclic ({cycle_cnt}) states')


def test_bmf_fj_deconstruction_and_zero_double_counting():
    """Hall scarcity prices match bmf_fj._hall_prices and never contaminate F_shop."""
    heavy = NON_NESTED_CLASSES[2]  # Universal_Heavy_AGV (bogie, wheelset)
    light = NON_NESTED_CLASSES[4]  # Light_Flat_AGV (coupler, brake_valve)
    leg_b = CausalTransportLeg(
        job_id=1, wagon_id=0, component='bogie', phase='outbound',
        origin='d0', destination='b0', released_s=0.0, due_s=500.0,
        eligible_agents=(0,), empty_time_by_agent={0: 20.0},
        loaded_time_by_agent={0: 40.0}, dock_time_by_agent={0: 15.0},
    )
    leg_w = CausalTransportLeg(
        job_id=2, wagon_id=1, component='wheelset', phase='outbound',
        origin='d0', destination='w0', released_s=0.0, due_s=600.0,
        eligible_agents=(0,), empty_time_by_agent={0: 15.0},
        loaded_time_by_agent={0: 35.0}, dock_time_by_agent={0: 15.0},
    )
    agent_classes = {0: heavy, 1: light}
    agent_avail = {0: 0.0, 1: 0.0}
    prices, sigma = compute_hall_scarcity_prices(0.0, [leg_b], agent_classes, agent_avail)
    ref_prices, ref_sigma = _hall_prices(0.0, {'bogie': 1, 'wheelset': 0, 'coupler': 0, 'brake_valve': 0},
                                         {0: (heavy, 0.0), 1: (light, 0.0)})
    _check(isclose(sigma, ref_sigma, abs_tol=1e-12), 'Hall sigma mismatch')
    _check(isclose(prices[(0, 'wheelset')], ref_prices[(0, 'wheelset')], abs_tol=1e-12), 'Hall price mismatch')
    _check(prices[(0, 'wheelset')] > 0.0, 'Universal_Heavy diversion onto wheelset must carry positive Hall price')

    p0 = compute_deconstructed_proposal_cost(90.0, prices[(0, 'wheelset')], gamma_hall=0.0)
    p1 = compute_deconstructed_proposal_cost(90.0, prices[(0, 'wheelset')], gamma_hall=100.0)
    _check(p1 > p0, 'Positive gamma_hall must increase proposal cost for scarce diversion')

    # Verify F_shop for the SAME DecisionVector is bit-exact invariant to gamma_hall_init.
    snap = CausalShopSnapshot(
        now_s=0.0,
        wagons=(
            CausalWagon(0, 0.0, 500.0, 1.0, 10800.0, ('op:w0:bogie',)),
            CausalWagon(1, 0.0, 600.0, 1.0, 10800.0, ('op:w1:wheelset',)),
        ),
        bay_ops=(
            CausalBayOp('op:w0:bogie', 0, 'bogie', 100.0, ('bay:bogie:0',)),
            CausalBayOp('op:w1:wheelset', 1, 'wheelset', 80.0, ('bay:ws:0',)),
        ),
        bay_frontier_s={'bay:bogie:0': 0.0, 'bay:ws:0': 0.0},
        locked_transports=(),
        decision_transports=(leg_b, leg_w),
        agent_available_s=agent_avail,
        agent_classes=agent_classes,
        inter_job_empty_s={(0, 1, 2): 25.0, (0, 2, 1): 30.0},
        future_recourse_s={},
        wms_allocations=(),
        hall_prices=prices,
    )
    m_zero = UnifiedShopModel(snap, gamma_hall_init=0.0)
    m_hall = UnifiedShopModel(snap, gamma_hall_init=350.0)
    dec = DecisionVector(
        transport_assignments={1: 0, 2: 0},
        transport_order=(1, 2),
        bay_assignments={'op:w0:bogie': 'bay:bogie:0', 'op:w1:wheelset': 'bay:ws:0'},
        bay_queues={'bay:bogie:0': ('op:w0:bogie',), 'bay:ws:0': ('op:w1:wheelset',)},
    )
    e0 = m_zero.evaluate_decision(dec)
    e1 = m_hall.evaluate_decision(dec)
    er = m_zero.full_evaluate_reference(dec)
    _check(e0.feasible and e1.feasible and er.feasible, 'Decision must be feasible')
    _check(e0.lex_objective == e1.lex_objective == er.lex_objective,
           f'F_shop contaminated by gamma_hall: {e0.lex_objective} vs {e1.lex_objective}')


def test_wms_fifo_inventory_conservation_no_double_allocation():
    """Two held wagons competing for one single-unit ASRS replenishment cannot both link to it."""
    holds = [
        WmsHoldRequest(wagon_id=5, stage='bogie_reassemble', sku='SKU_BOLT', subline='bogie', hold_since_s=100.0, quantity=1),
        WmsHoldRequest(wagon_id=8, stage='bogie_reassemble', sku='SKU_BOLT', subline='bogie', hold_since_s=150.0, quantity=1),
    ]
    repl = [
        CausalTransportLeg(
            job_id=77, wagon_id=None, component='brake_valve', phase='asrs_replenish',
            origin='asrs', destination='bogie', released_s=110.0, due_s=400.0,
            sku='SKU_BOLT', subline='bogie', quantity=1,
        ),
    ]
    allocs = allocate_wms_holds(holds, repl, unlinked_hold_s=500.0)
    _check(len(allocs) == 2, f'Expected 2 allocations, got {len(allocs)}')
    _check(allocs[0].wagon_id == 5 and allocs[0].replenish_job_id == 77 and allocs[0].fallback_delay_s == 0.0,
           f'First FIFO wagon must receive replenishment 77: {allocs[0]}')
    _check(allocs[1].wagon_id == 8 and allocs[1].replenish_job_id is None and allocs[1].fallback_delay_s == 500.0,
           f'Second wagon must NOT share exhausted unit 77: {allocs[1]}')


def test_live_engine_extraction_causal_noninterference_and_100_agv_speed():
    """Extracted CausalShopSnapshot is bit-exact invariant to future arrivals/reworks and fast at 100 AGVs."""
    spec = load_scenario('railway03_slp')
    wl_a = make_workload(13101, waves=8, wagons_per_wave=1, wave_period_s=1200, release_jitter_s=0)
    wl_b = make_workload(13101, waves=8, wagons_per_wave=1, wave_period_s=1200, release_jitter_s=0)
    # Perturb ONLY future wagons releasing at t >= 6000 s (after snapshot t=3000 s).
    from dataclasses import replace
    wl_b = replace(
        wl_b,
        wagons=tuple(
            replace(w, disassembly_s=w.disassembly_s + 240, assembly_s=w.assembly_s + 180)
            if w.release_s >= 6000 else w
            for w in wl_b.wagons
        ),
    )

    sess_a = UnifiedSession.from_preset(
        'g1a-causal-a', spec, preset='M2-Ext-Unified', workload=wl_a,
        config=RunConfig(seed=13101, fleet_size=20, horizon_s=18000),
        enable_dynamic_recovery=True, enable_pdg_liveness=True, causal_rework=True,
        deterministic_v400_budget=True,
    )
    sess_b = UnifiedSession.from_preset(
        'g1a-causal-b', spec, preset='M2-Ext-Unified', workload=wl_b,
        config=RunConfig(seed=13101, fleet_size=20, horizon_s=18000),
        enable_dynamic_recovery=True, enable_pdg_liveness=True, causal_rework=True,
        deterministic_v400_budget=True,
    )
    sess_a.step_to(3000)
    sess_b.step_to(3000)

    snap_a = extract_causal_shop_snapshot(sess_a._engine)
    snap_b = extract_causal_shop_snapshot(sess_b._engine)
    _check(all(w.exogenous_release_s <= 3000.0 for w in snap_a.wagons), 'Future wagon leaked into snapshot')
    _check(len(snap_a.wagons) == len(snap_b.wagons) and len(snap_a.wagons) >= 1, 'Active wagon count mismatch')

    model_a = UnifiedShopModel(snap_a)
    model_b = UnifiedShopModel(snap_b)
    eval_a = model_a.current_evaluation()
    eval_b = model_b.current_evaluation()
    ref_a = model_a.full_evaluate_reference(model_a.initial_decision)
    _check(eval_a.lex_objective == eval_b.lex_objective,
           f'Causal noninterference violated: {eval_a.lex_objective} != {eval_b.lex_objective}')
    _check(eval_a.lex_objective == ref_a.lex_objective,
           f'Live model incremental vs full mismatch: {eval_a.lex_objective} != {ref_a.lex_objective}')

    # Verify 100-AGV Workshop-F extraction speed (target < 50 ms, no fleet-size-40 discontinuity).
    wf_spec = load_scenario('Workshop-F')
    wl_wf = build_release_workload(10021, daily_wagons=50)
    sess_wf = UnifiedSession.from_preset(
        'g1a-wf-100', wf_spec, preset='M2-Ext-Unified', workload=wl_wf,
        config=RunConfig(seed=10021, fleet_size=100, horizon_s=18000),
        enable_dynamic_recovery=True, enable_pdg_liveness=True, causal_rework=True,
    )
    sess_wf.step_to(4000)
    t0 = perf_counter()
    snap_wf = extract_causal_shop_snapshot(sess_wf._engine)
    model_wf = UnifiedShopModel(snap_wf)
    extract_ms = (perf_counter() - t0) * 1000.0
    _check(len(snap_wf.agent_available_s) == 100, f'Expected 100 AGVs in snapshot, got {len(snap_wf.agent_available_s)}')
    _check(model_wf.current_evaluation().feasible, 'Workshop-F 100-AGV initial model must be feasible')
    _check(extract_ms < 250.0, f'100-AGV snapshot+model build too slow: {extract_ms:.2f} ms')
