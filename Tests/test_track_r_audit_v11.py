"""Integrity, manifest SHA-256, and path-hygiene verification tests for Track R (P5/P6) outputs."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import re

import pytest

ROOT = Path(__file__).resolve().parents[1]
P5_RESULTS = ROOT / "results" / "bogie_non_nested_v11"
P6_RESULTS = ROOT / "results" / "track_r_paper_audit_v11"


def _verify_dir_manifest(folder: Path) -> None:
    manifest = folder / "manifest.sha256"
    if not manifest.is_file():
        pytest.fail(f"Missing manifest: {manifest}")
    entries = [line.strip().split(None, 1) for line in manifest.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(entries) >= 3
    for expected_sha, rel in entries:
        target = folder / rel.strip()
        assert target.is_file(), f"Missing manifest artifact: {target}"
        actual_sha = sha256(target.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        assert actual_sha == expected_sha, f"SHA-256 mismatch for {target}"


def test_track_r_manifests_and_zero_local_host_paths():
    """Verify SHA-256 manifests and confirm zero local Windows paths leak into Track R artifacts or scripts."""
    _verify_dir_manifest(P5_RESULTS)
    _verify_dir_manifest(P6_RESULTS)

    host_pat = re.compile(r"(e:/Remote|E:\\Remote|C:\\Users|C:/Users)", re.IGNORECASE)
    for folder, exts in (
        (P5_RESULTS, {".md", ".json", ".bib", ".svg"}),
        (P6_RESULTS, {".md", ".json", ".bib", ".svg"}),
        (ROOT / "docs" / "papers", {".md", ".bib"}),
        (ROOT / "experiments" / "bogie_non_nested_v11", {".py"}),
        (ROOT / "experiments" / "track_r_paper_audit_v11", {".py"}),
    ):
        if not folder.exists():
            continue
        for p in folder.iterdir():
            if p.suffix in exts:
                txt = p.read_text(encoding="utf-8")
                assert not host_pat.search(txt), f"Hardcoded host path found in {p}"


def test_p5_benchmark_exact_and_integrity_invariants():
    """Verify Study 1 certified optimality, zero negative heuristic gaps, and zero integrity errors."""
    bench = json.loads((P5_RESULTS / "bogie_benchmark_results.json").read_text(encoding="utf-8"))
    assert bench["bitwise_repeat_verified"] is True
    assert bench["exact_certified_optimal_count"] == bench["exact_instance_count"] == 20
    assert bench["exact_max_solver_gap_pct"] == 0.0
    for row in bench["study1_instances"]:
        assert row["exact_status"] == "OPTIMAL"
        assert row["exact_gap"] == 0.0
        assert row["exact_errors"] == 0
        for m, mrow in row["methods"].items():
            assert mrow["errors"] == 0, f"Integrity errors on seed {row['seed']} {m}"
            assert mrow["gap_vs_exact_pct"] >= 0.0, f"Negative gap on seed {row['seed']} {m}: {mrow['gap_vs_exact_pct']}"


def test_p6_literature_and_physical_validation_invariants():
    """Verify full-text BibTeX ledger formatting and zero-contact physical replay invariants."""
    bib = (P6_RESULTS / "verified_track_r_refs.bib").read_text(encoding="utf-8")
    assert "@article{" in bib
    assert "FULL_TEXT_VERIFIED" in bib
    assert "shi_guo_2026_bogie" in bib

    phys = json.loads((P6_RESULTS / "physical_validation_results.json").read_text(encoding="utf-8"))
    assert phys["direction_a"]["total_contacts"] == 0
    assert phys["direction_b"]["total_contacts"] == 0
    assert phys["direction_a"]["all_dock_converged"] is True
