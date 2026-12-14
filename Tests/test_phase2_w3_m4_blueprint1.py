"""Comprehensive regression & acceptance suite for Blueprint 1 (M4 Online Joint Scheduler).

Covers all 8 mandatory Blueprint 1 acceptance invariants:
1. Parallel-bay RCPSP capacity c admits c simultaneous operations (vs legacy serial) & canonicalizes slots.
2. Productive-time calendar O(log m) inverse skips closed shifts and matches 1s brute-force integration.
3. Nested bogie completeness: resolve_operation_spec maps bogie_disassemble -> bogie family with work & bays.
4. Independent DETA priority forwarding works with enable_branch_dispatch_v2=False and shifts carrier choice.
5. Zero-side-effect rejection purity & strict separation of governor commits (N_gov) vs M4 commits (N_C).
6. V5 non-vacuous counterfactual gate rejects D1==D0 and maintains N_G >= N_V >= N_C >= N_D (N_C == N_D).
7. Planted deterministic fixture with shift deadline where V5 commits D1 != D0 and gains +1 wagon completion.
8. Paired causal ablation harness (V0..V5) emits valid JSON with deltas, bootstrap CIs, latency & telemetry.
"""
from dataclasses import replace
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from amr_sched.algorithms.core_sched_joint import (
    CoReSchedJointConfig,
    CoReSchedJointController,
    ProductiveCalendar,
    productive_completion,
    resolve_operation_spec,
)
from amr_sched.algorithms.deta import DETA
from amr_sched.algorithms.incremental_shop_eval import IncrementalShopEvaluator
from amr_sched.algorithms.online_crc_lns import (
    OnlineCRCLNSConfig,
    OnlineCRCLNSCoordinator,
    RollingItem,
    StationChoice,
)
from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.cvcr_bridge import (
    UnifiedJointProposal,
    m4_telemetry,
    validate_and_commit_joint_proposal,
    validate_and_commit_m4_counterfactual,
)
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine
from amr_sched.unified_runtime import load_scenario

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# Invariant 1: Parallel-bay RCPSP capacity & interchangeable-slot symmetry
# ---------------------------------------------------------------------------

def test_invariant1_parallel_bay_rcpsp_admits_c_simultaneous_ops_vs_legacy_serial():
    assert OnlineCRCLNSConfig().m4_eval_mode == "rcpsp"
    assert OnlineCRCLNSConfig(m4_eval_mode="legacy").m4_eval_mode == "legacy"
    with pytest.raises(ValueError):
        OnlineCRCLNSConfig(m4_eval_mode="unknown")

    for cap in (2, 3):
        items = tuple(
            RollingItem(i, "bogie", None, 200.0, 0.0, 30.0,
                        (StationChoice("B1", 0.0, 0.0, capacity=cap),))
            for i in range(cap)
        )
        rcpsp = OnlineCRCLNSCoordinator(OnlineCRCLNSConfig(m4_eval_mode="rcpsp"))
        inst_r, q_r = rcpsp.build_shop(items)
        ev_r = IncrementalShopEvaluator(inst_r, q_r)
        assert ev_r.makespan == pytest.approx(30.0)
        assert all(ev_r.slots[f"item:{i}"].start == 0.0 for i in range(cap))

        legacy = OnlineCRCLNSCoordinator(OnlineCRCLNSConfig(m4_eval_mode="legacy"))
        inst_l, q_l = legacy.build_shop(items)
        ev_l = IncrementalShopEvaluator(inst_l, q_l)
        assert ev_l.makespan == pytest.approx(30.0 * cap)


def test_invariant1_interchangeable_slot_relabeling_has_zero_fictitious_improvement():
    items = tuple(
        RollingItem(i, "bogie", None, 500.0, 0.0, 20.0,
                    (StationChoice("B1", 0.0, 0.0, capacity=2),))
        for i in range(2)
    )
    coord = OnlineCRCLNSCoordinator(OnlineCRCLNSConfig(m4_eval_mode="rcpsp"))
    result = coord.improving_repair(items, deadline_s=1e12)
    assert result is None
    assert coord.objective_delta == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# Invariant 2: O(log m) Productive-time calendar skips closed shifts
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("work,expected", [(1, 11), (4, 14), (5, 21), (10, 26)])
def test_invariant2_productive_calendar_inverse_skips_closed_shifts(work, expected):
    assert productive_completion(((10, 14), (20, 30), (40, 50)), 10, work) == expected


def test_invariant2_calendar_inverse_and_elapsed_match_brute_force_integration():
    intervals = ((3, 9), (14, 18), (23, 31), (40, 45))
    cal = ProductiveCalendar(intervals)
    # Closed-shift elapsed time consumes zero productive work
    assert cal.productive_elapsed(9.0, 14.0) == 0.0
    assert cal.productive_elapsed(18.0, 23.0) == 0.0
    assert cal.productive_elapsed(31.0, 40.0) == 0.0
    for start in range(0, 42):
        for work in range(0, 20):
            expected = start if not work else float("inf")
            remaining = work
            for sec in range(start, 60) if work else ():
                if any(a <= sec < b for a, b in intervals):
                    remaining -= 1
                    if remaining <= 0:
                        expected = sec + 1
                        break
            assert cal.completion_time(start, work) == expected


# ---------------------------------------------------------------------------
# Invariant 3: Nested bogie completeness & unknown stage rejection
# ---------------------------------------------------------------------------

def test_invariant3_nested_bogie_operation_completeness_and_unknown_stage_rejected():
    scenario = load_scenario("railway03_slp")
    workload = Workload((WagonSpec(0, 0, 10, (20, 25, 15, 12), 10),))
    engine = RFMarsEngine(
        scenario,
        workload=workload,
        config=RunConfig(fleet_size=8, horizon_s=1800),
        process_topology_mode="nested_blocks",
    )
    wagon = engine.wagons[0]
    op_id, family, bays, work, preds = resolve_operation_spec(engine, wagon, "bogie_disassemble")
    assert op_id == "0:bogie_disassemble"
    assert family == "bogie"
    assert len(bays) >= 1
    assert work > 0.0
    assert preds == ()

    _, _, _, _, core_preds = resolve_operation_spec(engine, wagon, "bogie_core")
    assert core_preds == ("0:bogie_disassemble",)
    _, _, _, _, reasm_preds = resolve_operation_spec(engine, wagon, "bogie_reassemble")
    assert set(reasm_preds) == {"0:bogie_core", "0:wheelset"}

    with pytest.raises(ValueError, match="Unknown productive stage"):
        resolve_operation_spec(engine, wagon, "bogus_stage_xyz")


# ---------------------------------------------------------------------------
# Invariant 4: Independent DETA priority transmission (enable_branch_dispatch_v2=False)
# ---------------------------------------------------------------------------

def test_invariant4_independent_deta_priority_works_without_branch_dispatch_v2():
    cfg = CoReSchedJointConfig(
        enable_branch_dispatch_v2=False,
        enable_m4_independent_deta_priority=True,
    )
    ctrl = CoReSchedJointController(cfg)
    j1 = SimpleNamespace(id=1, released_s=0.0, due_s=100.0, wagon=0, component="bogie", payload=1)
    j2 = SimpleNamespace(id=2, released_s=0.0, due_s=100.0, wagon=1, component="bogie", payload=1)
    a0 = SimpleNamespace(id=0)
    a1 = SimpleNamespace(id=1)
    fake_engine = SimpleNamespace(
        now=10.0,
        _joint_guidance=UnifiedJointProposal(0, 0.0, carrier_priority=(2, 1)),
    )
    # Without M4 priority: symmetric costs give (a0->j1, a1->j2) or equal;
    # With M4 priority (j2 ranked #0 > j1 ranked #1), j2 gets higher ETA weight
    # so the closer carrier (a0 with cost 10 vs a1 with cost 100) must serve j2!
    costs_with = {(0, 1): 10.0, (0, 2): 10.0, (1, 1): 100.0, (1, 2): 100.0}
    ranks = ctrl.transport_priorities(fake_engine, [j1, j2], [a0, a1], costs_with)
    assert ranks[2] < ranks[1]
    assert costs_with[(0, 2)] > costs_with[(0, 1)]
    assert costs_with[(1, 2)] > costs_with[(1, 1)]
    # Solve with DETA max-cardinality matching: a0 must be assigned to j2 (cost 10*1.15 + 100*1.075 < 10*1.075 + 100*1.15)
    deta = DETA()
    proposals = deta.propose(10.0, [j1, j2], [a0, a1], costs_with, prefer_costs=True, job_priority=ranks)
    matched = {r.carrier_id: r.job_id for r in proposals}
    assert matched[0] == 2 and matched[1] == 1


# ---------------------------------------------------------------------------
# Invariant 5: Zero-side-effect rejection purity & N_gov vs N_C separation
# ---------------------------------------------------------------------------

def test_invariant5_rejection_purity_and_governor_counter_separation():
    proposal = UnifiedJointProposal(3, 10, carrier_priority=(2, 1), preferred_stations=(((7, "disassembly"), "D1"),))
    assert replace(proposal, carrier_priority=(1, 2)).carrier_priority == (1, 2)
    assert proposal.carrier_priority == (2, 1)

    scenario = load_scenario("railway03_slp")
    workload = Workload((WagonSpec(0, 0, 10, (20, 20, 20, 20), 10),))
    engine = RFMarsEngine(scenario, workload=workload, config=RunConfig(fleet_size=8, horizon_s=1800))
    engine.step_to(5)
    before_guidance = engine._joint_guidance

    # Rejections of multiple kinds must leave _joint_guidance structurally identical
    bad_stale = UnifiedJointProposal(engine.calendar.epoch + 99, engine.now, carrier_priority=())
    assert not validate_and_commit_joint_proposal(engine, bad_stale).accepted
    assert engine._joint_guidance == before_guidance

    bad_drift = UnifiedJointProposal(engine.calendar.epoch, engine.now, execution_frontier_digest="bad-digest")
    assert not validate_and_commit_joint_proposal(engine, bad_drift).accepted
    assert engine._joint_guidance == before_guidance

    bad_stage = UnifiedJointProposal(
        engine.calendar.epoch, engine.now, preferred_stations=(((0, "bogie"), "nonexistent"),)
    )
    r_stage = validate_and_commit_joint_proposal(engine, bad_stage)
    assert not r_stage.accepted and r_stage.reason == "unsupported_station_preference"
    assert engine._joint_guidance == before_guidance

    # Governor commit must increment N_gov ONLY, never M4 N_C / accepted_proposals
    gov = UnifiedJointProposal(engine.calendar.epoch, engine.now, paused_carriers=frozenset(), source="governor")
    r_gov = validate_and_commit_joint_proposal(engine, gov)
    assert r_gov.accepted
    telem = m4_telemetry(engine)
    assert telem["N_gov"] == 1
    assert telem["N_C"] == 0
    assert telem["N_D"] == 0
    assert engine._joint_proposal_counts.get("accepted_proposals", 0) == 0


# ---------------------------------------------------------------------------
# Invariant 6: V5 non-vacuous gate rejects D1==D0 & preserves N_G >= N_V >= N_C >= N_D
# ---------------------------------------------------------------------------

def test_invariant6_v5_rejects_vacuous_proposal_and_preserves_counter_chain():
    scenario = load_scenario("railway03_slp")
    workload = Workload((WagonSpec(0, 0, 10, (20, 20, 20, 20), 10),))
    engine = RFMarsEngine(scenario, workload=workload, config=RunConfig(fleet_size=6, horizon_s=1800))
    engine.step_to(1)
    before_guidance = engine._joint_guidance

    # Empty / vacuous proposal produces D1 == D0 and MUST be rejected without mutating guidance
    vacuous = UnifiedJointProposal(engine.calendar.epoch, engine.now, station_sequence=(), carrier_priority=())
    receipt = validate_and_commit_m4_counterfactual(engine, vacuous, horizon_s=600.0)
    assert not receipt.accepted
    assert receipt.reason == "no_executable_decision_change"
    assert engine._joint_guidance == before_guidance

    telem = m4_telemetry(engine)
    assert telem["N_G"] == 1
    assert telem["N_V"] == 1
    assert telem["N_C"] == 0
    assert telem["N_D"] == 0
    assert telem["N_G"] >= telem["N_V"] >= telem["N_C"] >= telem["N_D"]


# ---------------------------------------------------------------------------
# Invariant 7: Planted deterministic fixture where V5 gains +1 wagon completion
# ---------------------------------------------------------------------------

def test_invariant7_planted_fixture_v5_changes_decision_and_gains_one_completion():
    """Planted deterministic fixture with a horizon/shift deadline:
    Wagon 0 (heavy/slow: 600s disassembly) arrives first at t=0;
    Wagon 1 (fast/urgent: 20s disassembly, short branches) arrives at t=0.
    With binding queue priority under V5, preferring Wagon 1 ahead of Wagon 0 at disassembly
    changes the executable start decision (D1 != D0) and achieves +1 wagon completion
    before the shift deadline T compared to V0 (FIFO/default ordering)!
    """
    scenario = load_scenario("MAP01_v2")
    # Put two wagons competing at disassembly when the single bay opens; limit horizon to shift cutoff
    slow_wagon = WagonSpec(0, 0, 1500, (1500, 1500, 1500, 1500), 1500)
    fast_wagon = WagonSpec(1, 0, 10, (10, 10, 10, 10), 10)
    workload = Workload((slow_wagon, fast_wagon))

    def _make_engine(binding_priority: bool, horizon_s: int):
        cfg = CoReSchedJointConfig(
            enable_online_m4=False,
            enable_m4_binding_queue_priority=binding_priority,
            enable_m4_independent_deta_priority=binding_priority,
            enable_m4_counterfactual_gate=binding_priority,
            enable_fleet_governor=False,
            enable_kitting_critical_chain=False,
        )
        eng = RFMarsEngine(
            scenario,
            workload=workload,
            config=RunConfig(fleet_size=8, horizon_s=horizon_s),
            enable_core_sched_joint=True,
            core_sched_config=cfg,
        )
        # Force single-bay disassembly contention by occupying other bays if >1 exist
        eng._bay_capacities["disassembly"] = 1
        dis_bays = list(eng.topology.facilities.get("disassembly", ()))
        for extra in dis_bays[1:]:
            eng._bay_outages[("disassembly", extra)] = float("inf")
        return eng

    shift_deadline_s = 2400

    eng_v0 = _make_engine(False, shift_deadline_s)
    eng_v5 = _make_engine(True, shift_deadline_s)

    dis_bay = eng_v5.topology.facilities["disassembly"][0]
    for eng in (eng_v0, eng_v5):
        eng.facility_queues[("disassembly", dis_bay)].clear()
        eng.facility_queues[("disassembly", dis_bay)].extend([eng.wagons[0], eng.wagons[1]])
        eng._exogenous_arrivals[0] = 0.0
        eng._exogenous_arrivals[1] = 0.0
        eng.events.clear()

    # Propose putting fast wagon 1 ahead of slow wagon 0 at disassembly
    proposal = UnifiedJointProposal(
        eng_v5.calendar.epoch,
        eng_v5.now,
        station_sequence=((1, "disassembly"), (0, "disassembly")),
    )
    receipt = validate_and_commit_m4_counterfactual(eng_v5, proposal, horizon_s=float(shift_deadline_s))
    assert receipt.accepted, f"Expected V5 acceptance on planted fixture, got {receipt}"

    telem = m4_telemetry(eng_v5)
    assert telem["N_G"] == 1 and telem["N_V"] == 1 and telem["N_C"] == 1 and telem["N_D"] == 1

    # Execute both to the shift deadline T
    eng_v0._start_process("disassembly", dis_bay)
    eng_v0.step_to(shift_deadline_s)
    eng_v5._start_process("disassembly", dis_bay)
    eng_v5.step_to(shift_deadline_s)

    comp_v0 = sum(1 for w in eng_v0.wagons.values() if w.completed_s is not None and w.completed_s <= shift_deadline_s)
    comp_v5 = sum(1 for w in eng_v5.wagons.values() if w.completed_s is not None and w.completed_s <= shift_deadline_s)
    assert comp_v5 == comp_v0 + 1, f"Expected V5 ({comp_v5}) == V0 ({comp_v0}) + 1 before shift closure"


# ---------------------------------------------------------------------------
# Invariant 8: M4-EXP paired causal ablation harness V0..V5 end-to-end
# ---------------------------------------------------------------------------

def test_invariant8_paired_ablation_harness_v0_to_v5_and_cpsat_clean(tmp_path):
    # Verify exact_fixed_layout_cpsat imports cleanly (F821 fixed)
    import amr_sched.unified_runtime.exact_fixed_layout_cpsat  # noqa: F401

    out_json = tmp_path / "m4_ablation.json"
    proc = subprocess.run(
        [
            sys.executable,
            "-B",
            str(ROOT / "tools" / "benchmark_r2_m4_paired.py"),
            "--variants", "V0,V1,V2,V3,V4,V5",
            "--strata", "R1_19",
            "--seeds", "101,102",
            "--horizon-s", "900",
            "--workers", "2",
            "--out-json", str(out_json),
        ],
        cwd=str(ROOT),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    data = json.loads(out_json.read_text(encoding="utf-8"))
    assert data["development_seeds"] == [101, 102]
    assert len(data["pairs"]) == 2
    for pair in data["pairs"]:
        assert pair["variants"] == ["V0", "V1", "V2", "V3", "V4", "V5"]
        for variant in pair["variants"]:
            telem = pair[variant]["joint_audit"]["m4_telemetry"]
            assert telem["N_G"] >= telem["N_V"] >= telem["N_C"] >= telem["N_D"], (variant, telem)
    v5_comp = [r for r in data["paired_deltas"] if r["arm"] == "V5" and r["metric"] == "completions"]
    assert len(v5_comp) == 1
    assert v5_comp[0]["bootstrap_95_ci"] is not None and len(v5_comp[0]["bootstrap_95_ci"]) == 2
