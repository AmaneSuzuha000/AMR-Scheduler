"""Verify formal Plan B B7 railway benchmark assets and SHA-256 manifest."""

from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path
import sys

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from amr_sched.unified_runtime.scenario_loader import load_scenario

_BENCHMARK_DIR = _ROOT / "scenes" / "benchmarks" / "v1"
_MANIFEST_PATH = _BENCHMARK_DIR / "manifest.sha256"
_EXPECTED_RAILWAY = {
    "railway01": ("railway01/rf_mars_runtime_bundle.json", 194),
    "railway02": ("railway02/rf_mars_runtime_bundle.json", 151),
    "railway03_slp": ("railway03/rf_mars_runtime_bundle.json", 88),
}


def _lf_sha256(path: Path) -> str:
    return sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def verify_assets(*, strict: bool = True) -> dict[str, str]:
    """Validate manifest hashes and formal loader provenance for all railway benchmarks."""
    if not _MANIFEST_PATH.is_file():
        raise FileNotFoundError(f"Benchmark manifest missing: {_MANIFEST_PATH}")
    digests: dict[str, str] = {}
    for raw_line in _MANIFEST_PATH.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        expected_hash, rel_path = line.split(None, 1)
        rel_path = rel_path.strip()
        target = _BENCHMARK_DIR / rel_path
        if not target.is_file():
            raise FileNotFoundError(f"Manifest entry missing on disk: {target}")
        actual_hash = _lf_sha256(target)
        if actual_hash != expected_hash:
            raise ValueError(f"SHA-256 mismatch for {rel_path}: expected {expected_hash}, got {actual_hash}")
        digests[rel_path] = actual_hash

    required_groups = {"G1", "G2", "G3", "G4", "G5", "G6"}
    for scenario_id, (bundle_rel, expected_nodes) in _EXPECTED_RAILWAY.items():
        if bundle_rel not in digests:
            raise KeyError(f"{bundle_rel} missing from manifest.sha256")
        spec = load_scenario(scenario_id, strict_assets=strict)
        if spec.asset_origin != "FORMAL_B7_PACK":
            raise AssertionError(f"{scenario_id}: expected FORMAL_B7_PACK, got {spec.asset_origin!r}")
        if spec.asset_sha256 != digests[bundle_rel]:
            raise AssertionError(f"{scenario_id}: loader sha256 {spec.asset_sha256!r} != {digests[bundle_rel]!r}")
        if not required_groups <= set(spec.runtime_bundle.keys()):
            missing = sorted(required_groups - set(spec.runtime_bundle.keys()))
            raise AssertionError(f"{scenario_id}: runtime_bundle missing groups {missing}")
        if spec.node_count != expected_nodes:
            raise AssertionError(f"{scenario_id}: expected {expected_nodes} nodes, got {spec.node_count}")
    return digests


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strict", action="store_true", help="Enforce strict formal asset verification")
    args = parser.parse_args()
    digests = verify_assets(strict=args.strict or True)
    print(f"Verified {len(digests)} formal benchmark files in {_BENCHMARK_DIR}:")
    for rel, digest in sorted(digests.items()):
        print(f"  {rel}: {digest[:16]}...")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
