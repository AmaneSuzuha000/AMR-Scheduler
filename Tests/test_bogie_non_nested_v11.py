"""Tests for P5 non-nested heterogeneous AGV & bogie maintenance joint scheduling."""

from __future__ import annotations

import pytest

from experiments.bogie_non_nested_v11.milp_exact_reference import (
    cp_model,
    solve_bogie_exact_cpsat,
    verify_small_b3_with_highs_sanity,
)
from experiments.bogie_non_nested_v11.model import (
    COMPONENTS,
    NESTED_HEAVY_AGV,
    NESTED_LIGHT_AGV,
    NESTED_MEDIUM_AGV,
    NON_NESTED_CLASSES,
    is_capability_matrix_nested,
    make_bogie_instance,
)
from experiments.bogie_non_nested_v11.schedulers import _hall_opportunity_costs, simulate_bogie_instance


def test_non_nested_vs_nested_capability_matrices():
    """Verify P5 non-nested tooling sets violate chain inclusion while nested control is a chain."""
    assert is_capability_matrix_nested(NON_NESTED_CLASSES) is False
    assert is_capability_matrix_nested((NESTED_HEAVY_AGV, NESTED_MEDIUM_AGV, NESTED_LIGHT_AGV)) is True


def test_highs_sanity_and_exact_cpsat_zero_gap():
    """Verify SciPy HiGHS sanity check runs everywhere and OR-Tools CP-SAT proves 0% gap."""
    highs = verify_small_b3_with_highs_sanity()
    assert highs["highs_success"] is True

    if cp_model is None:
        pytest.skip("ortools not installed")

    for kit in ("FULL_SERIAL_MATCHED", "HYBRID_KITTING"):
        inst = make_bogie_instance(9801, n_bogies=3, regime="Small", kitting_mode=kit)
        res = solve_bogie_exact_cpsat(inst, time_limit_s=15.0)
        assert res.solver_status == "OPTIMAL"
        assert res.solver_gap == 0.0
        assert not res.integrity_errors
        assert res.completed_bogies == 3


def test_hall_subset_scarcity_and_zero_violation_determinism():
    """Verify Hall-subset pressure prices overloaded non-nested subsets and simulator is bitwise repeatable."""
    inst = make_bogie_instance(9901, n_bogies=12, regime="Bridge_Scarce", kitting_mode="HYBRID_KITTING")
    agv_free = {a.id: 0 for a in inst.agents}
    # Create heavy demand strictly on frame so Universal_Heavy_AGV (bridge for frame/wheelset) prices frame protection
    pending = [{"bogie_id": i, "component": "frame", "phase": "out", "ready_s": 0, "due_s": 500} for i in range(6)]
    costs = _hall_opportunity_costs(inst, 0, agv_free, pending, [])
    univ = next(a for a in inst.agents if a.vclass.name == "Universal_Heavy_AGV")
    assert costs[(univ.id, "wheelset")] > costs[(univ.id, "frame")]

    r1 = simulate_bogie_instance(inst, "BMF_FJ")
    r2 = simulate_bogie_instance(inst, "BMF_FJ")
    assert not r1.integrity_errors
    assert r1.executed_legs == r2.executed_legs
    assert r1.objective_value == r2.objective_value

    for method in ("EDD_Dispatch", "Nested_SG_LADP", "BMF_FJ_NoHall", "BMF_FJ_NoFJ"):
        res = simulate_bogie_instance(inst, method)
        assert not res.integrity_errors
        assert res.completed_bogies == 12
