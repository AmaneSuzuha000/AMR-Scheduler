"""Stage J+ Wave 2 J-B registry, isolation and PDG ownership tests."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from amr_sched.stage_j.expert_pool import (
    DEFAULT_ASSET_ROOT,
    EXPERT_REGISTRY,
    FROZEN_EXPERT_ORDER,
    INDUSTRIAL_REGISTRY,
    LEGACY_GAPS,
    PINNED_COMMIT,
    repo_head,
    stage_isolated_launcher,
)
from tools.stage_j.audit_pdg_duality import classify_owner_events, physical_probe, static_audit

ROOT = Path(__file__).resolve().parents[1]


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def test_dual_channel_registry_honest_gaps() -> None:
    runnable = {x.id for x in INDUSTRIAL_REGISTRY if x.status == "RUNNABLE_INDUSTRIAL"}
    require(runnable == {"strong_decoupled", "h7_m0_bnb", "uok_rh"}, "unexpected industrial runnable set")
    by_id = {x.id: x for x in INDUSTRIAL_REGISTRY}
    for expert in FROZEN_EXPERT_ORDER:
        require(by_id[expert].status == "ADAPTATION_PENDING", f"{expert} must await adaptation")
        require(by_id[expert].gap_codes == LEGACY_GAPS, "gap codes must identify real schema/writer issues")
    require("OPTIONAL_FAULT_RESPONSE_NOT_INDEPENDENT_DISPATCHER" in by_id["JointRepair"].gap_codes, "JointRepair incorrectly promoted")
    require("NO_PHYSICAL_POLICY_INGRESS" in by_id["online_crc_lns"].gap_codes, "online_crc_lns missing ingress gap")
    require({x.id for x in EXPERT_REGISTRY if x.status == "ISOLATED_BENCHMARK"} == set(FROZEN_EXPERT_ORDER), "historical registry mismatch")


def test_launcher_staging_rejects_internal_and_preserves_parent(tmp_path: Path) -> None:
    modules, path = set(sys.modules), list(sys.path)
    with pytest.raises(ValueError, match="outside repository"):
        stage_isolated_launcher(ROOT / "not_allowed", ROOT / "tools/stage_j/legacy_worker.py", repo_head(ROOT))
    if DEFAULT_ASSET_ROOT.is_dir():
        stage_isolated_launcher(tmp_path, ROOT / "tools/stage_j/legacy_worker.py", repo_head(ROOT), timeout_s=120)
        manifest = json.loads((tmp_path / "launcher_manifest.json").read_text(encoding="utf-8"))
        require(manifest["source_commit"] == repo_head(ROOT), "live HEAD not pinned")
        require(manifest["assets"][0]["path"] == "legacy_worker.py", "wrong staged asset")
        require((tmp_path / "legacy_worker.py").read_bytes() == (ROOT / "tools/stage_j/legacy_worker.py").read_bytes(), "worker bytes differ")
    require(list(sys.path) == path, "parent sys.path mutated")
    require(set(sys.modules) == set(modules), "parent sys.modules mutated")
    require("torch" not in sys.modules, "parent imported torch")
    require("amr_sched.baselines" not in sys.modules and "amr_sched.rl" not in sys.modules, "parent imported historical packages")


def test_original_manifest_wrong_hash_rejected(tmp_path: Path) -> None:
    if not DEFAULT_ASSET_ROOT.is_dir():
        pytest.skip("external pinned export is absent")
    launcher = stage_isolated_launcher(tmp_path, ROOT / "tools/stage_j/legacy_worker.py", repo_head(ROOT), timeout_s=120)
    launcher.request_payload["original_manifest_sha256"] = "0" * 64
    response = launcher.run("probe")
    require(response.status == "UNAVAILABLE", "wrong historical manifest hash was accepted")


@pytest.mark.skipif(not DEFAULT_ASSET_ROOT.is_dir(), reason="external pinned export is absent")
def test_real_isolated_probe_and_pdg(tmp_path: Path) -> None:
    launcher = stage_isolated_launcher(tmp_path, ROOT / "tools/stage_j/legacy_worker.py", repo_head(ROOT), timeout_s=180)
    response = launcher.run("probe")
    require(response.status == "OK", f"real isolated probe failed: {response.error}")
    payload = response.payload or {}
    require(payload["rust_planner_available"] is True, "Rust planner unavailable")
    require(payload["hybrid_runtime"] == "current_shared_runtime_plus_pinned_f1fc1660_baselines_rl", "hybrid provenance missing")
    require(all(row["sha256"] for row in payload["historical_modules"].values()), "historical module hashes missing")
    response = launcher.run("pdg_probe", {"experts": ["V20_NAJS", "V20_1_NAJS", "rule_v10"]})
    require(response.status == "OK", f"PDG probe failed: {response.error}")
    probes = (response.payload or {})["probes"]
    require([p["monitor_count"] for p in probes] == [1, 1, 0], "unexpected PDG monitor ownership")
    require(all(len(row["sha256"]) == 64 for p in probes for row in p["checkpoint_provenance"]), "checkpoint SHA256 missing")
    require(all(row["path"].endswith(".npz") for p in probes for row in p["checkpoint_provenance"]), "PT checkpoint loaded")


def test_checkpoint_resolver_rejects_pt_backend_and_escape(tmp_path: Path) -> None:
    if not DEFAULT_ASSET_ROOT.is_dir():
        pytest.skip("external pinned export is absent")
    root = DEFAULT_ASSET_ROOT.resolve()
    manifest_path = root.parent / "asset_manifest.json"
    payload = {"original_asset_root": str(root), "original_manifest_path": str(manifest_path),
               "original_manifest_sha256": __import__("hashlib").sha256(manifest_path.read_bytes()).hexdigest(),
               "expected_source_commit": PINNED_COMMIT, "live_repo_root": str(ROOT)}
    spec = importlib.util.spec_from_file_location("stage_j_test_worker", ROOT / "tools/stage_j/legacy_worker.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    ns = module.__dict__
    manifest = ns["_verify_export"](root, manifest_path, payload["original_manifest_sha256"], PINNED_COMMIT)
    ns["ROOT"] = root
    ns["MANIFEST_ASSETS"] = {row["path"].casefold(): row for row in manifest["assets"]}
    ns["_CONFIG"] = payload
    with pytest.raises(ns["Unavailable"], match="forbidden"):
        ns["_guarded_open"](root / "amr_sched/checkpoints/v19/v19_hetero_rl.pt", "rb")
    with pytest.raises(ns["Unavailable"], match="backend"):
        ns["_checkpoint_path"]("v19/v19_hetero_rl.npz", "torch")
    with pytest.raises(ns["Unavailable"], match="outside"):
        ns["_checkpoint_path"]("../outside.npz", "numpy")
    path, sha, provenance = ns["_checkpoint_path"]("v19/v19_hetero_rl.pt", "numpy")
    require(path.suffix == ".npz" and len(sha) == 64 and provenance == "pinned_f1fc1660_export", "valid NPZ resolver failed")


def test_real_physical_pdg_single_owner() -> None:
    result = physical_probe()
    require(result["verdict"] == "PASS", f"physical PDG ownership failed: {result}")
    require(result["active_owner_count"] == 1, "physical writer has multiple PDG owners")


def test_pdg_static_and_synthetic_dual_controller_detection() -> None:
    if not DEFAULT_ASSET_ROOT.is_dir():
        pytest.skip("external pinned export is absent")
    static = static_audit()
    require(static["verdict"] == "PASS", "static ownership facts changed")
    require(all(static["facts"].values()), "required PDG static facts absent")
    single = classify_owner_events([
        {"instance_id": "UnifiedPDG:1", "kind": "construction"},
        {"instance_id": "UnifiedPDG:1", "kind": "review"},
        {"instance_id": "UnifiedPDG:1", "kind": "review"},
    ], writer="test")
    require(single["verdict"] == "PASS", "nested/same-instance reviews falsely counted as dual control")
    dual = classify_owner_events([
        {"instance_id": "A:1", "kind": "review"}, {"instance_id": "B:2", "kind": "review"},
    ], writer="test")
    require(dual["verdict"] == "FAIL", "two active controllers were not rejected")
    experimental = classify_owner_events([], writer="test", experimental_call=True)
    require(experimental["verdict"] == "FAIL", "experimental call was not rejected")
    unknown = classify_owner_events([], writer="test", unresolved_dynamic_edge=True)
    require(unknown["verdict"] == "UNKNOWN", "dynamic edge uncertainty was hidden")


def test_empty_owner_probe_is_unknown() -> None:
    result = classify_owner_events([], writer="test")
    require(result["verdict"] == "UNKNOWN", "empty PDG probe was treated as PASS")
