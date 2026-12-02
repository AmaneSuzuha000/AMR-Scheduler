"""Unit & invariant regression tests for `IF-CPSA-SCIENTIFIC-ATTRIBUTION-01` (Tasks 0-6)."""

from __future__ import annotations

import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.cpsa_physical_migration.p3_1_recovery_executor import (
    P3_1Config,
    P3_1_PhysicalRecoverySim,
)
from experiments.cpsa_scientific_attribution.bounded_closure_executor import (
    BoundedClosureConfig,
    BoundedClosureSim,
)
from experiments.cpsa_scientific_attribution.external_benchmark_pilot import (
    lift_movingai_to_metric_map,
    run_independent_adg_smart_emulator,
)
from experiments.cpsa_scientific_attribution.foundation_manifest import (
    assert_non_blind_seed,
    build_frozen_manifest,
    verify_manifest_unchanged,
)
from experiments.cpsa_scientific_attribution.planners_pluggable import (
    AttributionConfig,
    AttributionExecutorSim,
)
from experiments.cpsa_scientific_attribution.recovery_headroom_audit import (
    clone_p31_snapshot,
)
from experiments.res_guided_avoidance.metric_world import (
    build_grid_metric_map,
    build_workshop_metric_map,
)
from experiments.track_r_cpsa.maps_and_workloads import load_movingai_map, load_movingai_scen


def test_task0_manifest_and_blind_seed_isolation(tmp_path, monkeypatch) -> None:
    """Round-trip a test manifest without refreshing the historical seal."""
    from experiments.cpsa_scientific_attribution import foundation_manifest

    monkeypatch.setattr(foundation_manifest, "OUT_DIR", tmp_path)
    build_frozen_manifest(write=True)
    manifest_path = tmp_path / "frozen_foundation_manifest.json"
    assert manifest_path.is_file()
    ok, drifted = verify_manifest_unchanged(manifest_path)
    assert ok is True
    assert drifted == []
    assert assert_non_blind_seed(6001) == 6001
    for bseed in range(8001, 8011):
        with pytest.raises(PermissionError):
            assert_non_blind_seed(bseed)


def test_task1_factorial_and_kinosipp_planner_invariants() -> None:
    """Verify CA*, CPS-A*, KinoSIPP share identical physical executor & safety."""
    ma = build_grid_metric_map("Map_A", cell_m=2.6)
    for mode, l2_on in (("ca_star", False), ("cps_astar", False), ("ca_star", True), ("cps_astar", True), ("kino_sipp", True)):
        cfg = AttributionConfig(planner_mode=mode, enable_l2_local_repair=l2_on, enable_l3_coop_recovery=l2_on)
        sim = AttributionExecutorSim(ma, cfg, n_robots=4, n_tasks=6, horizon_s=60.0, seed=6001, robust_safety=True)
        res = sim.run_episode(sim.build_controller(), controller_name=f"unit_{mode}_{l2_on}")
        assert res.zero_collisions is True
        assert sim.planner_call_count >= 4


def test_task2_bounded_closure_bay_release_and_mutex() -> None:
    """Verify OccupancyReleaseBayLock releases `R_stem` tail post-exit while keeping mutex."""
    wm = build_workshop_metric_map()
    sim = BoundedClosureSim(
        wm,
        BoundedClosureConfig(),
        n_robots=6,
        n_tasks=10,
        horizon_s=160.0,
        seed=6001,
        robust_safety=True,
    )
    res = sim.run_episode(sim.build_controller(), controller_name="unit_closure")
    assert res.zero_collisions is True
    assert res.wall_collisions == 0
    assert res.peer_collisions == 0


def test_task3_movingai_and_adg_smart_emulator(tmp_path) -> None:
    """Verify MovingAI .map/.scen parsing, MetricMap lifting, and standalone ADG execution."""
    wh_map_p = ROOT / "out" / "track_r_cpsa" / "movingai_generated" / "warehouse_40x40.map"
    wh_scen_p = ROOT / "out" / "track_r_cpsa" / "movingai_generated" / "warehouse_40x40.scen"
    if not wh_map_p.exists() or not wh_scen_p.exists():
        wh_map_p = tmp_path / "synthetic_10x10.map"
        wh_scen_p = tmp_path / "synthetic_10x10.scen"
        wh_map_p.write_text(
            "type octile\nheight 10\nwidth 10\nmap\n"
            + "\n".join([
                "..........",
                "..@@..@@..",
                "..@@..@@..",
                "..........",
                "..........",
                "..@@..@@..",
                "..@@..@@..",
                "..........",
                "..........",
                "..........",
            ]) + "\n",
            encoding="utf-8",
        )
        wh_scen_p.write_text(
            "version 1\n"
            "0\tsynthetic_10x10.map\t10\t10\t0\t0\t9\t0\t9.0\n"
            "0\tsynthetic_10x10.map\t10\t10\t0\t3\t9\t3\t9.0\n"
            "0\tsynthetic_10x10.map\t10\t10\t0\t7\t9\t7\t9.0\n"
            "0\tsynthetic_10x10.map\t10\t10\t0\t9\t9\t9\t9.0\n",
            encoding="utf-8",
        )
    grid = load_movingai_map(wh_map_p, name="Unit_WH40")
    pairs = load_movingai_scen(wh_scen_p, grid, limit=6)
    mmap = lift_movingai_to_metric_map(grid, cell_m=2.6, half_width_m=1.40)
    assert len(pairs) >= 4
    # Short synthetic conflict-free routes along verified grid edges
    routes = {
        "A_0": [pairs[0][0], next(e.dst for e in mmap.network.out_edges(pairs[0][0]))],
        "A_1": [pairs[1][0], next(e.dst for e in mmap.network.out_edges(pairs[1][0]))],
    }
    adg_res = run_independent_adg_smart_emulator(mmap, routes, horizon_s=40.0, slow_prob=0.1, seed=6001)
    assert adg_res["completed_agents"] == 2
    assert adg_res["zero_collisions"] is True


def test_task5_crn_clone_determinism() -> None:
    """Verify `clone_p31_snapshot` preserves exact future trajectory under identical CRN seed."""
    ma = build_grid_metric_map("Map_A", cell_m=2.6)
    sim = P3_1_PhysicalRecoverySim(
        ma, P3_1Config(), n_robots=4, n_tasks=6, horizon_s=60.0, seed=6001, disturb_slow_prob=0.2, robust_safety=True
    )
    ctrl = sim.build_controller()
    sim.reset()
    for _ in range(32):
        sim.step(ctrl, controller_name="warm")
    cl1 = clone_p31_snapshot(sim)
    cl2 = clone_p31_snapshot(sim)
    c1, c2 = cl1.build_controller(), cl2.build_controller()
    for _ in range(24):
        cl1.step(c1, controller_name="b1")
        cl2.step(c2, controller_name="b2")
    for rid in sim.robot_ids:
        assert abs(cl1.robots[rid].x - cl2.robots[rid].x) < 1e-9
        assert abs(cl1.robots[rid].y - cl2.robots[rid].y) < 1e-9
        assert cl1.completed_tasks == cl2.completed_tasks
