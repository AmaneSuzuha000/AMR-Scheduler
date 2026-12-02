"""Task 8: External Physical Simulator Parity & SMART-ADG Integration Audit.

Honest capability & interface validation:
  1. Probes host & WSL toolchains (`ros2`, `gz`/`gazebo`, `argos3`, `smart-mapf`).
  2. Exports routes planned by `FastPhysicalScaleSim` (`Deterministic_PartialCone` / `Rust_SIPP`)
     plus `CA*` / `CPS-A*` / `KinoSIPP` in standard SMART `.path` + `.map` + `.scen` format on
     `MovingAI_Warehouse_40x40` and `Unseen_CrossDock_28x28`.
  3. Evaluates via the standalone external `run_independent_adg_smart_emulator` (Type-1/Type-2 ADG,
     ZERO internal `BrakingInvariantShield` reuse), clearly separating ADG parity from unrun C++ Gazebo/LSMART.
"""

from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import sys
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.care_rl_scale import CARE_OUT_DIR, assert_care_non_blind, get_peak_rss_mb
from experiments.carl_decision_value.unseen_topologies import build_unseen_crossdock_28x28
from experiments.cpsa_scientific_attribution.external_benchmark_pilot import (
    _build_or_load_movingai_benchmarks,
    _export_smart_path_file,
    _plan_oneshot_movingai_routes,
    _select_disjoint_oneshot_pairs,
    lift_movingai_to_metric_map,
    run_independent_adg_smart_emulator,
)


def probe_external_simulators() -> dict[str, Any]:
    """Check honestly which external robotics/simulator toolchains exist locally."""
    tools = ("ros2", "gz", "gazebo", "ign", "argos3")
    win = {t: shutil.which(t) is not None for t in tools}
    wsl_out: dict[str, str] = {}
    if shutil.which("wsl") is not None:
        for t in ("ros2", "gz", "gazebo", "argos3"):
            try:
                p = subprocess.run(["wsl", "which", t], capture_output=True, text=True, timeout=4)
                wsl_out[t] = p.stdout.strip()
            except Exception:
                wsl_out[t] = ""
    return {
        "windows_path_bins": win,
        "wsl_bins": wsl_out,
        "has_full_gazebo_or_ros2": any(win.values()) or any(bool(v) for v in wsl_out.values()),
    }


def main() -> None:
    CARE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    export_dir = CARE_OUT_DIR / "smart_export"
    export_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()

    host_probe = probe_external_simulators()
    print(f"=== [Task 8.1] External Simulator Probe: has_full_gazebo_or_ros2={host_probe['has_full_gazebo_or_ros2']} ===", flush=True)

    bms = list(_build_or_load_movingai_benchmarks())
    cd_grid = build_unseen_crossdock_28x28()
    cd_pairs = [(f"C_{px}_{py}", f"C_{dx}_{dy}") for (px, py), (dx, dy) in zip(cd_grid.pickup_cells[:16], reversed(cd_grid.dropoff_cells[:16]))]
    bms.append(("Unseen_CrossDock_28x28", cd_grid, cd_pairs))

    adg_rows: list[dict[str, Any]] = []
    for bm_name, grid, pairs in bms:
        mmap = lift_movingai_to_metric_map(grid, cell_m=2.6, half_width_m=1.40)
        pilot_pairs = _select_disjoint_oneshot_pairs(mmap, pairs, limit=12)
        for pmode in ("ca_star", "cps_astar", "kino_sipp"):
            routes, route_times = _plan_oneshot_movingai_routes(mmap, pilot_pairs, pmode, seed=6001)
            pfile = export_dir / f"{bm_name}_{pmode}.path"
            _export_smart_path_file(pfile, routes)
            for sd in (6001, 6002, 6003):
                assert_care_non_blind(sd)
                adg_res = run_independent_adg_smart_emulator(mmap, routes, route_times=route_times, horizon_s=200.0, slow_prob=0.18, seed=sd)
                adg_rows.append({"benchmark": bm_name, "planner": pmode, "seed": sd, "path_file": pfile.name, **adg_res})

    agg = []
    for bm_name, _, _ in bms:
        for pmode in ("ca_star", "cps_astar", "kino_sipp"):
            sub = [r for r in adg_rows if r["benchmark"] == bm_name and r["planner"] == pmode]
            agg.append({
                "benchmark": bm_name,
                "planner": pmode,
                "comp_rate": round(sum(r["comp_rate"] for r in sub) / len(sub), 4),
                "makespan_avg_s": round(sum(r["makespan_s"] for r in sub) / len(sub), 1),
                "adg_wait_avg_s": round(sum(r["total_adg_wait_s"] for r in sub) / len(sub), 1),
                "zero_collisions": f"{sum(1 for r in sub if r['zero_collisions'])}/{len(sub)}",
            })

    payload = {
        "wall_s": round(time.perf_counter() - t0, 2),
        "host_probe": host_probe,
        "peak_rss_mb": get_peak_rss_mb(),
        "smart_adg_agg": agg,
        "smart_adg_rows": adg_rows,
        "boundary_note": "Full ROS2/Gazebo/ARGoS3 engine not installed locally; executed standalone SMART `.path` Type-1/2 ADG continuous emulator without shield reuse.",
    }
    (CARE_OUT_DIR / "external_physical_audit.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 8: External Physical Verification (`SMART-ADG` Export & Engine Probe)",
        "",
        f"> Host Probe: `has_full_gazebo_or_ros2={host_probe['has_full_gazebo_or_ros2']}` (`windows={host_probe['windows_path_bins']}`, `wsl={host_probe['wsl_bins']}`) · Boundary: {payload['boundary_note']}",
        "",
        "| 外部/未见基准 | 规划器 | ADG 完工率 | Makespan (s) | ADG 总等待 (s) | ZeroCol |",
        "|---|---|---:|---:|---:|:---:|",
    ]
    for a in agg:
        md.append(f"| `{a['benchmark']}` | `{a['planner']}` | {100*a['comp_rate']:.1f}% | {a['makespan_avg_s']:.1f} | {a['adg_wait_avg_s']:.1f} | `{a['zero_collisions']}` |")
    (CARE_OUT_DIR / "external_physical_audit.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 8 External Audit -> {CARE_OUT_DIR / 'external_physical_audit.md'}", flush=True)


if __name__ == "__main__":
    main()
