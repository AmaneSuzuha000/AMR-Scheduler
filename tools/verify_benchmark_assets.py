"""Verify formal Plan B B7 railway benchmark assets and SHA-256 manifest."""

from __future__ import annotations

import argparse
import sys
from hashlib import sha256
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

# Direct script execution adds the repository root before importing the runtime.
from amr_sched.unified_runtime.scenario_loader import load_scenario  # noqa: E402

_BENCHMARK_DIR = _ROOT / "scenes" / "benchmarks" / "v1"
_MANIFEST_PATH = _BENCHMARK_DIR / "manifest.sha256"
_EXPECTED_RAILWAY = {
    "railway01": ("railway01/rf_mars_runtime_bundle.json", 194),
    "railway02": ("railway02/rf_mars_runtime_bundle.json", 151),
    "railway03_slp": ("railway03/rf_mars_runtime_bundle.json", 88),
}


# Distilled evidence has its own custody hashes. The authored asset manifest
# remains the source of the nine railway asset digests.
_EVIDENCE_SHA256 = {
    "evidence/v2140_pareto_envelope.json": "d90b8f69206d31a58c76f2484f554ba20852dbb2d0526956ba31476e1045faaa",
    "evidence/w1_codesign_summary.json": "5e7d02756bdbad894e4c326b49e9c726a5077640b37edcacc5ec537d3e66c77e",
    "evidence/w4_hil_closed_loop_audit.json": "04b48e72855d55a529a91b9690d78ec222ca7d7bf01f32d3f5138fd37a1f12a1",
}


def _lf_sha256(path: Path) -> str:
    return sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def verify_manifest_signature(
    manifest_path: Path, signature_path: Path, public_key_pem_path: Path
) -> None:
    """Verify an Ed25519 signature over canonical LF manifest bytes."""
    if not signature_path.is_file():
        raise FileNotFoundError(f"Manifest signature missing: {signature_path}")
    if not public_key_pem_path.is_file():
        raise FileNotFoundError(f"Public key PEM missing: {public_key_pem_path}")
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    pub = load_pem_public_key(public_key_pem_path.read_bytes())
    if not isinstance(pub, Ed25519PublicKey):
        raise ValueError("Public key must be an Ed25519 public key")
    raw_sig = signature_path.read_bytes()
    if len(raw_sig) != 64:
        try:
            raw_sig = bytes.fromhex(raw_sig.decode("ascii").strip())
        except Exception as exc:
            raise ValueError("Ed25519 signature must be 64 raw bytes or hex-encoded") from exc
    payload = manifest_path.read_bytes().replace(b"\r\n", b"\n")
    pub.verify(raw_sig, payload)


def verify_assets(
    *,
    strict: bool = True,
    benchmark_dir: Path | None = None,
    check_orphans: bool = True,
    signature_path: Path | None = None,
    public_key_path: Path | None = None,
) -> dict[str, str]:
    """Validate manifest hashes, orphan absence, optional signature, and formal loader provenance."""
    bench_dir = _BENCHMARK_DIR if benchmark_dir is None else benchmark_dir
    manifest_path = bench_dir / "manifest.sha256"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Benchmark manifest missing: {manifest_path}")
    if (signature_path is None) != (public_key_path is None):
        raise ValueError("Both --signature and --public-key must be supplied together")
    if signature_path is not None and public_key_path is not None:
        verify_manifest_signature(manifest_path, signature_path, public_key_path)
    digests: dict[str, str] = {}
    for raw_line in manifest_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        expected_hash, rel_path = line.split(None, 1)
        rel_path = rel_path.strip()
        target = bench_dir / rel_path
        if not target.is_file():
            raise FileNotFoundError(f"Manifest entry missing on disk: {target}")
        actual_hash = _lf_sha256(target)
        if actual_hash != expected_hash:
            raise ValueError(f"SHA-256 mismatch for {rel_path}: expected {expected_hash}, got {actual_hash}")
        digests[rel_path] = actual_hash

    verified_evidence = set()
    for rel_path, expected_hash in _EVIDENCE_SHA256.items():
        target = bench_dir / rel_path
        if not target.is_file():
            if benchmark_dir is None:
                raise FileNotFoundError(f"Distilled evidence missing on disk: {target}")
            continue
        actual_hash = _lf_sha256(target)
        if actual_hash != expected_hash:
            raise ValueError(f"SHA-256 mismatch for {rel_path}: expected {expected_hash}, got {actual_hash}")
        verified_evidence.add(rel_path)

    if check_orphans:
        orphans = sorted(
            p.relative_to(bench_dir).as_posix()
            for p in bench_dir.rglob("*")
            if p.is_file()
            and p.name != "manifest.sha256"
            and not p.name.endswith(".sig")
            and p.relative_to(bench_dir).as_posix() not in digests
            and p.relative_to(bench_dir).as_posix() not in verified_evidence
        )
        if orphans:
            raise ValueError(f"Unmanifested orphan benchmark file(s) found under {bench_dir}: {orphans}")

    if benchmark_dir is None:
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--strict",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Enforce strict formal asset verification (default: enabled; pass --no-strict to relax loader check)",
    )
    parser.add_argument(
        "--check-orphans",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Reject unmanifested files under scenes/benchmarks/v1/ (default: enabled)",
    )
    parser.add_argument("--signature", type=Path, default=None, help="Optional Ed25519 signature file over manifest.sha256")
    parser.add_argument("--public-key", type=Path, default=None, help="Optional Ed25519 PEM public key matching --signature")
    args = parser.parse_args(argv)
    digests = verify_assets(
        strict=args.strict,
        check_orphans=args.check_orphans,
        signature_path=args.signature,
        public_key_path=args.public_key,
    )
    print(f"Verified {len(digests)} formal benchmark files in {_BENCHMARK_DIR}:")
    for rel, digest in sorted(digests.items()):
        print(f"  {rel}: {digest[:16]}...")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
