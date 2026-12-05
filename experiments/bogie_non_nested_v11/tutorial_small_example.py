"""Worked 3-bogie, 6-AGV non-nested pedagogical example comparing CP-SAT Optimal vs BMF-FJ & baselines."""

from __future__ import annotations

from pathlib import Path
import sys

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from experiments.bogie_non_nested_v11.milp_exact_reference import solve_bogie_exact_cpsat, verify_small_b3_with_highs_sanity
from experiments.bogie_non_nested_v11.model import (
    COMPONENTS,
    NON_NESTED_CLASSES,
    is_capability_matrix_nested,
    make_bogie_instance,
)
from experiments.bogie_non_nested_v11.schedulers import simulate_bogie_instance


def main() -> int:
    """Run worked 3-bogie pedagogical demonstration and verify exact CP-SAT + integrity audits."""
    print("=== P5 Non-Nested Bogie Overhaul Worked Example (B=3, Non-Nested Fleet) ===")
    print(f"Capability classes nested? {is_capability_matrix_nested(NON_NESTED_CLASSES)} (expected False)")
    print("\n1. Tooling-Specialized Non-Nested Capability Matrix:")
    header = f"{'Class':<22}" + "".join(f"{c:>15}" for c in COMPONENTS)
    print(header)
    for vc in NON_NESTED_CLASSES:
        row = f"{vc.name:<22}" + "".join(f"{('YES' if vc.permits(c) else '-'):>15}" for c in COMPONENTS)
        print(row)

    inst = make_bogie_instance(9801, n_bogies=3, regime="Small", kitting_mode="FULL_SERIAL_MATCHED")
    print(f"\nInstance: {inst.name} | AGVs={len(inst.agents)} | Jobs={len(inst.jobs)}")
    for j in inst.jobs:
        print(f"  Bogie B{j.id}: rel={j.release_s}s, due={j.due_s}s, disasm={j.disasm_s}s, asm={j.asm_s}s, refurb={dict(j.refurb_s)}")

    highs = verify_small_b3_with_highs_sanity()
    print(f"\nHiGHS MILP sanity check: {highs}")

    exact = solve_bogie_exact_cpsat(inst, time_limit_s=15.0)
    print(
        f"\n[EXACT CP-SAT] status={exact.solver_status}, gap={exact.solver_gap:.4%}, "
        f"tardiness={exact.total_tardiness_s}s, makespan={exact.makespan_s}s, "
        f"obj={exact.objective_value}, integrity_errors={len(exact.integrity_errors)}"
    )
    assert exact.solver_status == "OPTIMAL" and exact.solver_gap == 0.0 and not exact.integrity_errors

    print("\n2. Heuristic & Decomposition Comparison vs CP-SAT Optimal:")
    for method in ("BMF_FJ", "Rolling_MILP", "GA_Memetic", "Nested_SG_LADP", "EDD_Dispatch"):
        res = simulate_bogie_instance(inst, method)
        gap_pct = 100.0 * (res.objective_value - exact.objective_value) / max(1, exact.objective_value)
        print(
            f"  {method:<16} obj={res.objective_value:>6} (gap={gap_pct:+6.2f}%)  "
            f"tard={res.total_tardiness_s:>4}s  cmax={res.makespan_s:>4}s  "
            f"ontime={res.on_time_rate:.0%}  errors={len(res.integrity_errors)}"
        )
        assert not res.integrity_errors, res.integrity_errors
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
