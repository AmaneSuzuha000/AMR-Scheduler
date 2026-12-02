"""Truly Unseen Procedural Topologies & Large-Scale Grid Builders (Task 3, 4 & 5).

Provides brand-new topologies NEVER used in Track R, S1-S3 Dev, or Training:
  - `Unseen_CrossDock_28x28`: Multi-bay staggered docking stalls & central trunk corridor
    (realistic U3 stochastic-service exit spillover & bay admission bottlenecks).
  - `Unseen_MergeLoop_24x24`: Bidirectional merge loops with blind occluded chicanes
    (stresses occluded junction anticipation without fitting Map_A / Occluded_Jct).
  - `Unseen_Chicane_18x18`: Narrow criss-cross S-chicanes forcing non-trivial REORDER vs REROUTE.
  - `ScaleA_Warehouse_80x60`: High-capacity 4800-cell rack-and-cross-aisle MovingAI grid
    supporting up to 1000 AGVs safely without degenerate cell saturation.
"""

from __future__ import annotations

import pathlib
import sys
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.network import Network, Node, NodeKind
from experiments.cpsa_scientific_attribution.external_benchmark_pilot import lift_movingai_to_metric_map
from experiments.res_guided_avoidance.metric_world import MetricMap
from experiments.track_r_cpsa.maps_and_workloads import GridMapSpec, _make_grid_spec


def build_unseen_crossdock_28x28() -> GridMapSpec:
    """28x28 staggered multi-bay cross-dock stressing stochastic loading/exit spillover."""
    w, h = 28, 28
    obs: set[tuple[int, int]] = set()
    # Upper and lower service bay stalls separated by 1-cell stub walls
    for x in range(2, w - 2):
        if x % 3 == 0:
            for y in (1, 2, 3, h - 4, h - 3, h - 2):
                obs.add((x, y))
    # Interior central bulkhead pillars with narrow dual gates
    for bx in (7, 13, 19):
        for y in range(8, 20):
            if y not in (11, 16):
                obs.add((bx, y))
    pickups = [(x, 2) for x in range(1, w - 1) if (x, 2) not in obs and x % 3 != 0]
    dropoffs = [(x, h - 3) for x in range(1, w - 1) if (x, h - 3) not in obs and x % 3 != 0]
    return _make_grid_spec("Unseen_CrossDock_28x28", w, h, obs, pickups, dropoffs)


def build_unseen_mergeloop_24x24() -> GridMapSpec:
    """24x24 concentric blind merge loops with 4 staggered chokepoints."""
    w, h = 24, 24
    obs: set[tuple[int, int]] = set()
    for wall_r in (4, 8):
        x0, x1 = wall_r, w - 1 - wall_r
        y0, y1 = wall_r, h - 1 - wall_r
        for x in range(x0, x1 + 1):
            if x not in (6, 17) if wall_r == 4 else x not in (11, 12):
                obs.add((x, y0))
                obs.add((x, y1))
        for y in range(y0 + 1, y1):
            if y not in (11, 12) if wall_r == 4 else y not in (9, 14):
                obs.add((x0, y))
                obs.add((x1, y))
    # Corner blind bastions inside outer loop
    for cx, cy in ((2, 2), (21, 2), (2, 21), (21, 21)):
        obs.add((cx, cy))
    pickups = [(x, 1) for x in range(3, w - 3, 3) if (x, 1) not in obs]
    dropoffs = [(x, h - 2) for x in range(3, w - 3, 3) if (x, h - 2) not in obs]
    return _make_grid_spec("Unseen_MergeLoop_24x24", w, h, obs, pickups, dropoffs)


def build_unseen_chicane_18x18() -> GridMapSpec:
    """18x18 staggered zigzag chicanes balancing detour capacity vs tight throat priorities."""
    w, h = 18, 18
    obs: set[tuple[int, int]] = set()
    for rx, y_gap in ((4, 4), (9, 13), (13, 5)):
        for y in range(1, h - 1):
            if y not in (y_gap, y_gap + 1, h // 2):
                obs.add((rx, y))
    pickups = [(1, y) for y in range(2, h - 2, 2) if (1, y) not in obs]
    dropoffs = [(w - 2, y) for y in range(2, h - 2, 2) if (w - 2, y) not in obs]
    return _make_grid_spec("Unseen_Chicane_18x18", w, h, obs, pickups, dropoffs)


def build_scale_a_warehouse_80x60() -> GridMapSpec:
    """Large 80x60 fulfillment warehouse grid (~3,700 traversable cells) for 100..1000 AGVs."""
    w, h = 80, 60
    obs: set[tuple[int, int]] = set()
    cross_y = {8, 18, 29, 30, 41, 51}
    for rx in range(5, w - 5, 6):
        for dx in (0, 1):
            for y in range(3, h - 3):
                if y not in cross_y:
                    obs.add((rx + dx, y))
    pickups = [
        (x, y)
        for x in range(4, w - 4)
        for y in range(3, h - 3)
        if (x, y) not in obs and y not in cross_y and (x % 6 in (2, 3))
    ]
    dropoffs = (
        [(x, 0) for x in range(2, w - 2, 2) if (x, 0) not in obs]
        + [(x, h - 1) for x in range(2, w - 2, 2) if (x, h - 1) not in obs]
        + [(0, y) for y in range(2, h - 2, 2) if (0, y) not in obs]
        + [(w - 1, y) for y in range(2, h - 2, 2) if (w - 1, y) not in obs]
    )
    return _make_grid_spec("ScaleA_Warehouse_80x60", w, h, obs, pickups, dropoffs)


def build_scale_b_continuous_map(n_robots: int, cell_m: float = 2.6) -> MetricMap:
    """Build appropriately spacious continuous rack/cross-aisle MetricMap for Scale B tier."""
    if n_robots <= 16:
        grid = build_unseen_crossdock_28x28()
    elif n_robots <= 32:
        from experiments.track_r_cpsa.maps_and_workloads import build_map_rooms_32x32
        grid = build_map_rooms_32x32()
    elif n_robots <= 64:
        from experiments.track_r_cpsa.maps_and_workloads import build_map_warehouse_40x40
        grid = build_map_warehouse_40x40()
    else:
        grid = build_scale_a_warehouse_80x60()
    return lift_movingai_to_metric_map(grid, cell_m=cell_m, half_width_m=1.40)


def build_unseen_carl_scenario(sc: str) -> tuple[MetricMap, int, int, float, dict[str, Any]]:
    """Scenario builder supporting all genuinely unseen validation topologies."""
    if sc == "Unseen_CrossDock_28x28":
        mp = lift_movingai_to_metric_map(build_unseen_crossdock_28x28(), cell_m=2.6, half_width_m=1.40)
        return mp, 10, 20, 220.0, dict(disturb_slow_prob=0.18, obs_noise_pos_m=0.06, reservation_lag_s=0.4)
    if sc == "Unseen_MergeLoop_24x24":
        mp = lift_movingai_to_metric_map(build_unseen_mergeloop_24x24(), cell_m=2.6, half_width_m=1.40)
        return mp, 8, 16, 200.0, dict(n_intruders=2, occluded_los=True, disturb_slow_prob=0.16, obs_noise_pos_m=0.06, reservation_lag_s=0.4)
    if sc == "Unseen_Chicane_18x18":
        mp = lift_movingai_to_metric_map(build_unseen_chicane_18x18(), cell_m=2.6, half_width_m=1.40)
        return mp, 6, 12, 180.0, dict(n_intruders=1, occluded_los=True, disturb_slow_prob=0.18, obs_noise_pos_m=0.06)
    from experiments.carl_decision_value.causal_integrity import build_carl_scenario
    return build_carl_scenario(sc)
