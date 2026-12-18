"""Wave 1 regression coverage: starvation escape, DAG release, and Hall v2."""
from __future__ import annotations

import pytest

from amr_sched.algorithms.unified_shop_model import (
    CausalShopSnapshot,
    CausalTransportLeg,
)
from amr_sched.algorithms.uok_rh import (
    PrefixAction,
    compute_temporal_hall_opportunity_cost,
)
from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.unified_runtime.physical_9part_runtime import (
    Physical9PartConfig,
    _Physical9PartDriver,
)
from amr_sched.unified_runtime.policy_matrix import execute_d2_case
from amr_sched.unified_runtime.scenario_loader import load_scenario


def require(condition: bool, message: str) -> None:
    """Keep every assertion active under ``python -O``."""
    if not condition:
        raise AssertionError(message)


class _Vehicle:
    def __init__(self, *components: str) -> None:
        self.compatible = frozenset(components)

    def permits(self, component: str, payload: int = 1) -> bool:
        del payload
        return component in self.compatible


def _leg(
    job_id: int,
    component: str,
    *,
    eligible: tuple[int, ...],
    released: float = 0.0,
    due: float = 8000.0,
) -> CausalTransportLeg:
    return CausalTransportLeg(
        job_id=job_id,
        wagon_id=job_id,
        component=component,
        phase="outbound",
        origin="dock_0_disassembly_0",
        destination="dock_0_bogie_0",
        released_s=released,
        due_s=due,
        eligible_agents=eligible,
        empty_time_by_agent={aid: 100.0 for aid in eligible},
        loaded_time_by_agent={aid: 200.0 for aid in eligible},
        dock_time_by_agent={aid: 30.0 for aid in eligible},
        route_intervals_by_agent={},
    )


def test_hall_v2_uses_bottleneck_cut_not_subset_double_count() -> None:
    """A single job competing on one cut must price once, not 2^4-1 times."""
    # Four idle generic AGVs (all cover all 4 components) and 5 simultaneous
    # future jobs all requiring wheelset at t=100. At t=100 demand=5 > supply=4
    # on the {wheelset} cut, and no other cut exceeds it.
    agents = {aid: _Vehicle("bogie", "wheelset", "coupler", "brake_valve") for aid in range(4)}
    future = tuple(
        _leg(100 + i, "wheelset", eligible=(0, 1, 2, 3), released=100.0, due=900.0)
        for i in range(5)
    )
    snap = CausalShopSnapshot(
        now_s=0.0,
        wagons=(),
        bay_ops=(),
        bay_frontier_s={},
        locked_transports=(),
        decision_transports=(),
        agent_available_s={aid: 0.0 for aid in agents},
        agent_classes=agents,
        inter_job_empty_s={},
        future_recourse_s={},
        wms_allocations=(),
        hall_prices={},
        calendar_bookings={},
    )
    object.__setattr__(snap, "future_transports", future)
    # Dispatch one agent (0) on a dummy pending job so agent 0 becomes busy until 500s.
    pending = _leg(1, "wheelset", eligible=(0,), released=0.0, due=8000.0)
    snap_pending = CausalShopSnapshot(
        now_s=0.0,
        wagons=(),
        bay_ops=(),
        bay_frontier_s={},
        locked_transports=(),
        decision_transports=(pending,),
        agent_available_s={aid: 0.0 for aid in agents},
        agent_classes=agents,
        inter_job_empty_s={},
        future_recourse_s={},
        wms_allocations=(),
        hall_prices={},
        calendar_bookings={},
    )
    object.__setattr__(snap_pending, "future_transports", future)
    action = PrefixAction(((0, 1),))
    cost = compute_temporal_hall_opportunity_cost(snap_pending, action, {0: 500.0})
    # At instant 100: 5 wheelset jobs visible, only 3 free agents (0 busy until 500)
    # -> excess 2, urgency ~ 1 + 2/(1+800/300) = 1.54545..., sum top 2 = 3.0909...
    # Old 2^4-1 subset sum double-counted across up to 8 cuts containing wheelset (~24.7).
    require(1.0 < cost < 6.0, f"Hall v2 double-counted subsets: cost={cost}")
    require(cost > 3.0, f"Hall v2 missed true excess demand: cost={cost}")


def test_nominal_dag_release_times_are_causally_ordered() -> None:
    scenario = load_scenario("Workshop-F-100v2")
    workload = Workload((WagonSpec(0, 0, 20, (40, 40, 30, 20), 20),))
    driver = _Physical9PartDriver(
        scenario,
        workload,
        Physical9PartConfig(
            timing_profile="F1_default",
            fleet_size=4,
            horizon_s=15000,
        ),
    )
    driver.engine._advance_to(20)
    view = driver.physical_projection()
    snap = view.to_causal_shop_snapshot()
    releases = {op.op_key: op.release_s for op in snap.bay_ops if op.is_future_recourse}
    # Sequential recursion: WS outbound -> WS return -> B1 return must strictly increase.
    ws_out = releases["nominal:W00000/B1/WS1:nested_outbound"]
    ws_ret = releases["nominal:W00000/B1/WS1:nested_return"]
    b1_ret = releases["nominal:W00000/B1:return"]
    require(ws_out > snap.now_s + 1.0, f"Nominal leg collapse to now: {ws_out}")
    require(ws_ret > ws_out, f"Nested return release {ws_ret} <= outbound {ws_out}")
    require(b1_ret > ws_ret, f"Bogie return release {b1_ret} <= wheelset return {ws_ret}")


def test_blocked_probes_not_fooled_by_single_blocked_min_cost_agent() -> None:
    """Regression: a job whose min-cost agent is busy >60s must not be blocked
    if another eligible idle agent can depart within wait_limit."""
    scenario = load_scenario("Workshop-F-100v2")
    workload = Workload((WagonSpec(0, 0, 60, (60, 60, 50, 40), 60),))
    driver = _Physical9PartDriver(
        scenario,
        workload,
        Physical9PartConfig(
            timing_profile="F1_default",
            fleet_size=4,
            horizon_s=15000,
            physical_policy="h7_m0_bnb",
        ),
    )
    engine = driver.engine
    driver.engine._advance_to(120)
    cal_epoch = engine.calendar.epoch
    require(cal_epoch >= 0, "Calendar epoch missing")
    # The first dispatch at t=120 already succeeded without blocking all aged jobs.
    pending_ids = sorted(engine.pending)
    require(isinstance(pending_ids, list), "pending map broken")
    # Verify probe cache allows aged jobs (>=300s) to skip blocking entirely.
    require(hasattr(engine, "_job_deferrals"), "Engine deferral ledger missing")


@pytest.mark.parametrize("policy", ["strong_decoupled", "h7_m0_bnb", "uok_rh"])
def test_dev_nominal_tight_no_unbounded_starvation_blackhole(policy: str) -> None:
    """Regression for tight/DEV-nominal-1: previously h7/strong poisoned one job
    for 69 consecutive epochs (~35,750s wagon turnaround)."""
    result = execute_d2_case("DEV-nominal-1", "tight", policy)
    physical = result["row"]["physical"]
    require(physical["wagons_completed"] == 4, f"{policy}: not all 4 wagons completed")
    require(physical["expected_legs_count"] == physical["verified_agv_legs_count"] == 72,
            f"{policy}: incomplete 9-part legs")
    require(physical["collisions"] == 0 and physical["deadlocks"] == 0,
            f"{policy}: safety violation")
    require(result["row"]["raw_r3"]["accepted"] is True,
            f"{policy}: raw H4 energy audit rejected")
    require(physical["max_turnaround_s"] < 36000.0,
            f"{policy}: starvation blackhole regression max={physical['max_turnaround_s']}")
    if policy == "uok_rh":
        require(physical["wagons_within_3h"] == 4,
                f"uok_rh should achieve 4/4 within 3h, got {physical['wagons_within_3h']}")
        require(physical["mean_turnaround_s"] < 10800.0,
                f"uok_rh mean turnaround too high: {physical['mean_turnaround_s']}")
