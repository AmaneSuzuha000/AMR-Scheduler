"""Task 0: Frozen Foundation Manifest, Module Boundaries & Blind-Seed Protection.

Strictly enforces Research Brain guardrails:
  - Seals SHA-256 digests of frozen P3.1, P4, R1_Robust, official CPS-A*,
    Rust planner crates, and Track B references without modifying them.
  - Exposes read-only blind-seed guard rejecting seeds 8001..8010.
  - Emits `out/cpsa_scientific_attribution/frozen_foundation_manifest.json`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
import pathlib
import subprocess
import sys
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OUT_DIR = ROOT / "out" / "cpsa_scientific_attribution"
TRACKED_MANIFEST = ROOT / "results" / "ea_cpsipp_closure" / "frozen_foundation_manifest.json"
FORBIDDEN_BLIND_SEEDS: frozenset[int] = frozenset(range(8001, 8011))
DEV_SEEDS: tuple[int, ...] = (6001, 6002, 6003)
VALIDATION_SEEDS: tuple[int, ...] = (6004, 6005)
ATTRIBUTION_SEEDS: tuple[int, ...] = DEV_SEEDS + VALIDATION_SEEDS

FROZEN_COMPONENTS: dict[str, list[str]] = {
    "planner_reference": [
        "experiments/cpsa_physical_migration/official_ref_adapter.py",
        "experiments/stp_research_reset/upper_planners.py",
        "amr_sched/planners/spacetime_astar.py",
        "amr_sched/planners/rust_spacetime_astar.py",
        "amr_sched/planners/rust_sipp_planner.py",
        "crates/spacetime_planner/src/astar.rs",
        "crates/spacetime_planner/src/sipp.rs",
        "crates/spacetime_planner/src/slot_field.rs",
    ],
    "executor_p3_1_baseline": [
        "experiments/cpsa_physical_migration/unified_cpsa_executor.py",
        "experiments/cpsa_physical_migration/p3_1_recovery_executor.py",
        "experiments/stp_research_reset/audit_env.py",
    ],
    "safety_r1_robust": [
        "experiments/res_guided_avoidance/geometry_and_shield.py",
        "experiments/res_guided_avoidance/metric_world.py",
        "experiments/res_guided_avoidance/gate1_headroom_audit.py",
    ],
    "dual_fidelity_p4_interface": [
        "experiments/cpsa_physical_migration/p4_unified_interface.py",
        "experiments/foundation_audit/execution_interface.py",
    ],
    "track_b_frozen": [
        "amr_sched/simulation.py",
        "amr_sched/baselines/policy_registry.py",
    ],
}


def assert_non_blind_seed(seed: int) -> int:
    """Abort immediately if a script ever passes blind holdout seeds 8001-8010."""
    s = int(seed)
    if s in FORBIDDEN_BLIND_SEEDS:
        raise PermissionError(f"Blind holdout seed {s} in 8001-8010 is strictly isolated.")
    return s


def assert_seeds_isolated(seeds: list[int] | tuple[int, ...]) -> list[int]:
    return [assert_non_blind_seed(s) for s in seeds]


@dataclass(frozen=True)
class ModuleBoundarySpec:
    """Explicit separation between planner, physical executor, recovery, and interface."""

    planner_role: str = "Route & spacetime reservation search (CA* vs CPS-A* vs KinoSIPP)"
    executor_role: str = "Continuous unicycle kinematics, SpinTurn+Polyline tracking, BrakingInvariantShield, BayLock mutex, L1 slack shift"
    recovery_role: str = "Stall-triggered causal recovery (KEEP / SHIFT / REORDER / L2 REROUTE / L3 COOPERATE)"
    interface_role: str = "P4 dual-fidelity SubmitTransportTask / QueryETA / QueryOccupancy / QueryExecutionCommitment / ReceiveExecutionEvent"


def _sha256_file(path: pathlib.Path) -> str:
    data = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def build_frozen_manifest(*, write: bool = True) -> dict[str, Any]:
    """Capture immutable SHA-256 digests & module boundaries for Phase 0."""
    digests: dict[str, dict[str, Any]] = {}
    for group, rel_paths in FROZEN_COMPONENTS.items():
        grp: dict[str, Any] = {}
        for rel in rel_paths:
            p = ROOT / rel
            if not p.exists():
                raise FileNotFoundError(f"Frozen component missing: {rel}")
            grp[rel] = {
                "sha256": _sha256_file(p),
                "bytes": p.stat().st_size,
            }
        digests[group] = grp

    try:
        git_head = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=str(ROOT), text=True, timeout=5
        ).strip()
    except Exception:
        git_head = "unknown"

    manifest: dict[str, Any] = {
        "program": "IF-CPSA-SCIENTIFIC-ATTRIBUTION-01",
        "git_head": git_head,
        "dev_seeds": list(DEV_SEEDS),
        "validation_seeds": list(VALIDATION_SEEDS),
        "forbidden_blind_seeds": sorted(FORBIDDEN_BLIND_SEEDS),
        "rl_training_permitted": False,
        "module_boundaries": asdict(ModuleBoundarySpec()),
        "frozen_digests": digests,
    }
    if write:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        out_path = OUT_DIR / "frozen_foundation_manifest.json"
        out_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


# Audited v2.15.0 FFI thread-safety & unified workspace loader successors.
# Maps relative path -> (sealed_phase0_sha256, audited_v2150_sha256) so the
# historical manifest JSON stays immutable while any unreviewed drift fails.
AUDITED_V2150_FFI_SUCCESSORS: dict[str, tuple[str, str]] = {
    "amr_sched/planners/rust_spacetime_astar.py": (
        "e81597454a915811cfbc4f232783f98611ef5637ee5ac56a4041185c66a1d9ec",
        "10fb15670bbfb26e5be419bfb1ea8ef8ce28478e06997bfc307e1b2d4011c80e",
    ),
    "amr_sched/planners/rust_sipp_planner.py": (
        "8677e4715fc696f8ab130ed66d76244ecef203513be48e75d8f0eae596379fb3",
        "8dfdcb58037da4469010059a2cfbaa8479caf59831ee290d7f2e912c049c90e8",
    ),
}


def verify_manifest_unchanged(manifest_path: pathlib.Path | None = None) -> tuple[bool, list[str]]:
    """Verify no frozen dependency changed since Phase 0 manifest capture."""
    if manifest_path is not None:
        mp = manifest_path
    else:
        local_mp = OUT_DIR / "frozen_foundation_manifest.json"
        mp = local_mp if local_mp.exists() else TRACKED_MANIFEST
    manifest = json.loads(mp.read_text(encoding="utf-8"))
    drifted: list[str] = []
    for _grp, entries in manifest["frozen_digests"].items():
        for rel, meta in entries.items():
            p = ROOT / rel
            if not p.exists():
                drifted.append(rel)
                continue
            actual = _sha256_file(p)
            expected = meta["sha256"]
            if actual != expected:
                successor = AUDITED_V2150_FFI_SUCCESSORS.get(rel)
                if successor is None or expected != successor[0] or actual != successor[1]:
                    drifted.append(rel)
    return (len(drifted) == 0), drifted


if __name__ == "__main__":
    m = build_frozen_manifest(write=True)
    ok, diffs = verify_manifest_unchanged()
    total_files = sum(len(v) for v in m["frozen_digests"].values())
    print(f"Saved frozen_foundation_manifest.json: files={total_files}, self_verify={ok}, git_head={m['git_head'][:10]}")
