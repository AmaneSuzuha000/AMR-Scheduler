"""Unit, invariant, and evidence-integrity tests for `amr_sched.mesoteflow` and `v1.6.0` audits."""
from __future__ import annotations

from dataclasses import dataclass
import json
import pathlib
from Tests.sealed_archive import sealed_text
from types import SimpleNamespace

import pytest

from amr_sched.mesoteflow import (
    CONTINUOUS_POLICIES,
    DISCRETE_POLICIES,
    FROZEN_CORE_SHA256,
    FULL,
    NO_SHADOW,
    Agent,
    Geometry,
    MesoTEFlow,
    P,
    RoutePrices,
    braking_distance,
    physical_switch_cost,
    progress_switch_cost,
    verify_frozen_core_sha256,
)

ROOT = pathlib.Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class _SyntheticTask:
    task_id: str
    pickup: tuple[int, int]
    dropoff: tuple[int, int]
    due_tick: int


def _synthetic_layout() -> dict:
    # 7x5 two-corridor grid with a central choke obstacle forcing primary + bypass corridors.
    grid = [
        [0, 0, 0, 0, 0, 0, 0],
        [0, 1, 1, 0, 1, 1, 0],
        [0, 0, 0, 0, 0, 0, 0],
        [0, 1, 1, 0, 1, 1, 0],
        [0, 0, 0, 0, 0, 0, 0],
    ]
    return {"grid": grid, "chokes": [(3, 2)]}


def test_frozen_core_sha256_integrity():
    ok, digest = verify_frozen_core_sha256()
    assert ok, f"MesoTE-Flow frozen core digest mismatch: {digest} != {FROZEN_CORE_SHA256}"


def test_policy_registries_and_invalid_arm_rejected():
    assert FULL in DISCRETE_POLICIES
    assert FULL in CONTINUOUS_POLICIES
    geo = Geometry.from_layout(_synthetic_layout())
    with pytest.raises(ValueError, match="Unknown MesoTE-Flow arm"):
        MesoTEFlow(geo, arm="NonExistentArm", continuous=False)


def test_discrete_match_satisfies_theorem1_and_theorem2_invariants():
    geo = Geometry.from_layout(_synthetic_layout())
    planner = MesoTEFlow(geo, arm=FULL, continuous=False)
    agents = [
        Agent(aid="R0", cell=(0, 0), binding="T1", period=1, progress=0.4),
        Agent(aid="R1", cell=(0, 4), binding=None, period=2, progress=0.0),
    ]
    tasks = [
        _SyntheticTask("T1", (3, 2), (6, 0), due_tick=18),
        _SyntheticTask("T2", (3, 2), (6, 4), due_tick=22),
    ]
    decision = planner.match(
        tick=5,
        agents=agents,
        tasks=tasks,
        blocked=frozenset(),
        claims=[("R0", (3, 2), 8, 1.0)],
        active=2,
    )
    assert decision is not None
    assert set(decision.matching.keys()) == {"R0", "R1"}
    assert len({tid for tid in decision.matching.values() if tid is not None}) == 2
    # Shadow prices must be non-negative and self-exclusion safe.
    for aid, rp in decision.prices.items():
        assert rp.get(((3, 2), 8), 0.0) >= 0.0
    summary = planner.audit.summary()
    assert summary["thm1_checks"] >= P.passes
    assert summary["thm1_violations"] == 0
    assert summary["thm2_step_violations"] == 0
    assert summary["thm2_bound_holds"] is True


def test_continuous_route_hysteresis_vetoes_marginal_diversion_while_moving():
    geo = Geometry.from_layout(_synthetic_layout())
    planner = MesoTEFlow(geo, arm=FULL, continuous=True)
    robot = SimpleNamespace(
        cell=(0, 2),
        speed=P.max_speed,
        base=[],
        horizon=[((1, 2), 0), ((2, 2), 0), ((3, 2), 0)],
        cancel_pending=False,
    )
    neighbors = {cell: set(adj) for cell, adj in geo.graph.items()}
    distances = {(0, 2): 6, (1, 2): 5, (2, 2): 4, (3, 2): 3, (0, 1): 6, (0, 0): 6, (1, 0): 5, (2, 0): 4}
    incumbent_expected = [((0, 2), 10), ((1, 2), 11), ((2, 2), 12), ((3, 2), 13)]
    # A slightly shorter alternative route should be vetoed while braking cost is high.
    candidate = [((0, 2), 10), ((0, 1), 11), ((0, 0), 12), ((1, 0), 13)]
    prices = RoutePrices(geo, [0.1] * len(geo.curvature), {}, tick=10, relative=10 % P.bucket_width)

    def _pack(path):
        out = []
        for idx in range(1, len(path)):
            out.append((path[idx][0], 0))
        return out

    chosen = planner.route_horizon(
        robot=robot,
        start=(0, 2),
        goal=(6, 2),
        tick=10,
        neighbors=neighbors,
        distances=distances,
        nr={},
        er={},
        aid="R0",
        candidate=candidate,
        prices=prices,
        pack_path=_pack,
    )
    assert chosen == incumbent_expected
    assert planner.audit.counts["route_diversions_vetoed"] == 1
    assert braking_distance(P.max_speed) > 0.0
    assert physical_switch_cost(P.max_speed, 1.0) > 0.0
    assert progress_switch_cost(0.5) >= P.kappa_min


def test_drop_shadow_ablation_disables_shadow_pricing():
    geo = Geometry.from_layout(_synthetic_layout())
    planner = MesoTEFlow(geo, arm=NO_SHADOW, continuous=False)
    agents = [Agent(aid="R0", cell=(0, 0))]
    tasks = [_SyntheticTask("T1", (3, 2), (6, 2), due_tick=20)]
    decision = planner.match(tick=1, agents=agents, tasks=tasks, blocked=frozenset(), claims=[], active=1)
    assert decision is not None
    assert decision.prices == {}
    assert planner.audit.counts["thm1_checks"] == 0


def test_v160_public_audit_artifacts_parse_and_preserve_zero_violation_ledgers():
    meso_dir = ROOT / "results" / "mesoteflow"
    ea_dir = ROOT / "results" / "ea_cpsipp_closure"

    p2_2 = json.loads(sealed_text(meso_dir / "p2_2_audit_result.json"))
    assert p2_2["status"] == "pass"
    assert p2_2["total_unexpected_violations"] == 0
    assert p2_2["exit_code"] == 0

    frozen = json.loads(sealed_text(meso_dir / "MESOTEFLOW_FROZEN_SHA256.json"))
    assert any(v == FROZEN_CORE_SHA256 for v in frozen.values() if isinstance(v, str)) or (
        FROZEN_CORE_SHA256 in json.dumps(frozen)
    )

    m1 = json.loads(sealed_text(meso_dir / "confirm_master_summary.json"))
    assert "discrete" in json.dumps(m1)

    m2 = json.loads(sealed_text(meso_dir / "m2_summary.json"))
    assert "DAD_Theta_2026" in json.dumps(m2)
    assert "Anytime_PIBT_EDF" in json.dumps(m2)

    e12 = json.loads(sealed_text(ea_dir / "e1_e2_summary.json"))
    assert "H4b_FilteredExec" in json.dumps(e12)
    assert "PBS_Continuous_Shield" in json.dumps(e12)
