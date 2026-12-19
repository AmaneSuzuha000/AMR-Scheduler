"""Static and untimed dynamic PDG single-writer ownership audit.

Finite probes cannot prove global absence of dual control.  Unknown dynamic
edges are retained explicitly and never converted into a global impossibility
claim.  Historical experiment files are parsed as data, never imported.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

from amr_sched.stage_j.expert_pool import (
    DEFAULT_ASSET_ROOT,
    DEFAULT_MANIFEST,
    PINNED_COMMIT,
    atomic_write_json,
    ensure_external_out_dir,
    repo_head,
    stage_isolated_launcher,
    verify_original_assets,
)

ROOT = Path(__file__).resolve().parents[2]
STATIC_FILES = (
    "amr_sched/cvcr/pdg_liveness.py",
    "amr_sched/unified_runtime/pdg_bridge.py",
    "amr_sched/unified_runtime/rf_mars_engine.py",
)
EXPERIMENT_FILES = (
    "experiments/v20_1_closure/pdg2_monitor.py",
    "experiments/v20_1_closure/pdg2_escape.py",
)
PDG_TOKENS = ("pdg", "PDG", "PersistentEscapeMemory", "exit_free_components")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _calls(node: ast.AST) -> list[tuple[str, int]]:
    result = []
    for item in ast.walk(node):
        if isinstance(item, ast.Call):
            try:
                name = ast.unparse(item.func)
            except (ValueError, TypeError):
                name = "UNKNOWN"
            if any(token in name for token in PDG_TOKENS) or any(token in name for token in ("observe_and_maybe_escalate", "review", "nominate")):
                result.append((name, item.lineno))
    return result


def scan_source(relative: str, source: bytes, origin: str) -> dict[str, Any]:
    digest = hashlib.sha256(source).hexdigest()
    try:
        tree = ast.parse(source, filename=relative)
    except SyntaxError as exc:
        return {"file": relative, "origin": origin, "sha256": digest, "status": "UNKNOWN", "error": str(exc),
                "imports": [], "calls": [], "untracked_dynamic_edges": []}
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend({"module": alias.name, "alias": alias.asname, "line": node.lineno} for alias in node.names if any(t in alias.name for t in PDG_TOKENS))
        elif isinstance(node, ast.ImportFrom) and any(t in (node.module or "") for t in PDG_TOKENS):
            imports.extend({"module": node.module, "name": alias.name, "alias": alias.asname, "line": node.lineno} for alias in node.names)
    dynamic = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = ast.unparse(node.func) if not isinstance(node.func, ast.Lambda) else "lambda"
            if name in {"getattr", "importlib.import_module", "__import__", "eval", "exec"}:
                dynamic.append({"call": name, "line": node.lineno, "resolution": "UNKNOWN"})
    return {"file": relative, "origin": origin, "sha256": digest, "status": "OK",
            "imports": imports, "calls": [{"call": n, "line": line} for n, line in _calls(tree)],
            "untracked_dynamic_edges": dynamic}


def static_audit(asset_root: Path = DEFAULT_ASSET_ROOT, manifest_path: Path = DEFAULT_MANIFEST) -> dict[str, Any]:
    manifest_sha = verify_original_assets(asset_root, manifest_path)
    records = []
    for relative in STATIC_FILES:
        path = ROOT / relative
        records.append(scan_source(relative, path.read_bytes(), "live_repo"))
    for relative in ("amr_sched/baselines/policy_registry.py", "amr_sched/rl/env.py"):
        records.append(scan_source(relative, (asset_root / relative).read_bytes(), "pinned_f1fc1660_export"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    exported = {row["path"] for row in manifest["assets"]}
    git = subprocess.run(["git", "ls-tree", "-r", "--name-only", PINNED_COMMIT, "--", *EXPERIMENT_FILES],
                         cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=True).stdout.splitlines()
    for relative in EXPERIMENT_FILES:
        record = scan_source(relative, (asset_root / relative).read_bytes(), "pinned_f1fc1660_export")
        record.update({"in_manifest": relative in exported, "in_git_at_pinned_commit": relative in git})
        records.append(record)
    facts = {
        "unified_pdg_reuses_exit_free_components_and_persistent_escape_memory": _contains("amr_sched/unified_runtime/pdg_bridge.py", "exit_free_components") and _contains("amr_sched/unified_runtime/pdg_bridge.py", "PersistentEscapeMemory"),
        "rf_mars_constructs_pdg_even_when_recover_false": "self._pdg = UnifiedPDG(recover=enable_pdg_liveness" in (ROOT / "amr_sched/unified_runtime/rf_mars_engine.py").read_text(encoding="utf-8"),
        "legacy_installs_v20_and_v20_1_monitors": all(_contains("amr_sched/baselines/policy_registry.py", name, root=asset_root) for name in ("PDGLivenessTracker()", "PDG2SCCLivenessMonitor()", "observe_and_maybe_escalate")),
    }
    experimental_edges = [r for r in records if r["file"] in EXPERIMENT_FILES and (r["imports"] or r["calls"])]
    unknown_dynamic_edges = [
        {"file": record["file"], "edges": record["untracked_dynamic_edges"]}
        for record in records if record.get("untracked_dynamic_edges")
    ]
    return {"schema_version": "stage-j.pdg-static.v1", "records": records, "facts": facts,
            "original_manifest_sha256": manifest_sha,
            "experimental_import_or_call_sites": experimental_edges,
            "unknown_dynamic_edges": unknown_dynamic_edges,
            "verdict": "UNKNOWN" if (not all(facts.values())
                                      or any(r["status"] != "OK" for r in records)) else "PASS"}


def _contains(relative: str, token: str, *, root: Path = ROOT) -> bool:
    return token in (root / relative).read_text(encoding="utf-8")


def classify_owner_events(events: list[dict[str, Any]], *, writer: str, experimental_call: bool = False,
                          unresolved_dynamic_edge: bool = False) -> dict[str, Any]:
    """Count events per actual instance, not per nested ``super()`` frame."""
    by_instance: dict[str, Counter[str]] = {}
    for event in events:
        by_instance.setdefault(str(event["instance_id"]), Counter())[str(event["kind"])] += 1
    active = [key for key, counts in by_instance.items() if counts["review"] or counts["construction"]]
    if experimental_call or len(active) > 1:
        verdict = "FAIL"
    elif unresolved_dynamic_edge or len(active) != 1:
        verdict = "UNKNOWN"
    else:
        verdict = "PASS"
    return {"writer": writer, "verdict": verdict, "instance_counts": {k: dict(v) for k, v in by_instance.items()},
            "active_owner_count": len(active), "experimental_call": experimental_call,
            "scope_note": "finite untimed probe; not a global impossibility proof"}


def physical_probe() -> dict[str, Any]:
    """Construct a tiny two-wagon engine and count exact-type PDG events."""
    from amr_sched.unified_runtime.pdg_bridge import UnifiedPDG
    from amr_sched.unified_runtime.physical_9part_runtime import (
        Physical9PartConfig,
        _Physical9PartDriver,
    )
    from amr_sched.unified_runtime.scenario_loader import load_scenario
    from tools.benchmark_stage_i_100agv import build_workload
    events: list[dict[str, Any]] = []
    original_init = UnifiedPDG.__init__
    original_review = UnifiedPDG.review

    def init(self: Any, *args: Any, **kwargs: Any) -> None:
        original_init(self, *args, **kwargs)
        events.append({"instance_id": f"{type(self).__name__}:{id(self)}", "kind": "construction"})

    def review(self: Any, *args: Any, **kwargs: Any) -> Any:
        events.append({"instance_id": f"{type(self).__name__}:{id(self)}", "kind": "review"})
        before = len(self.memory.entries)
        result = original_review(self, *args, **kwargs)
        events.append({"instance_id": f"{type(self).__name__}:{id(self)}", "kind": "state_mutation" if len(self.memory.entries) != before else "read_only_review"})
        return result
    config = Physical9PartConfig(fleet_size=2, horizon_s=600,
                                 physical_asrs_replenishment=False, enable_finished_putaway=False)
    try:
        UnifiedPDG.__init__ = init
        UnifiedPDG.review = review
        driver = _Physical9PartDriver(load_scenario("Workshop-F-100v2"), build_workload(2, 600, daily_paced=False), config)
        driver.engine._pdg.review(driver.engine)
    finally:
        UnifiedPDG.__init__ = original_init
        UnifiedPDG.review = original_review
    return classify_owner_events(events, writer="RFMarsEngine")


def legacy_probe(launcher_dir: Path, asset_root: Path = DEFAULT_ASSET_ROOT,
                 manifest: Path = DEFAULT_MANIFEST) -> dict[str, Any]:
    launcher = stage_isolated_launcher(launcher_dir, ROOT / "tools/stage_j/legacy_worker.py", repo_head(ROOT), timeout_s=120,
                                       original_asset_root=asset_root, original_manifest_path=manifest)
    result = launcher.run("pdg_probe", {"experts": ["V20_NAJS", "V20_1_NAJS", "rule_v10"]})
    if result.status != "OK":
        return {"writer": "AMRReschedulingEnv", "verdict": "UNKNOWN", "error": result.error}
    probes = list((result.payload or {}).get("probes", []))
    if not probes:
        return {"writer": "AMRReschedulingEnv", "verdict": "UNKNOWN", "probes": [],
                "scope_note": "finite untimed probe; not a global impossibility proof"}
    if any("monitor_count" not in probe for probe in probes):
        return {"writer": "AMRReschedulingEnv", "verdict": "UNKNOWN", "probes": probes,
                "scope_note": "finite untimed probe; not a global impossibility proof"}
    expected_counts = {"V20_NAJS": 1, "V20_1_NAJS": 1, "rule_v10": 0}
    identifiers = [probe.get("expert") for probe in probes]
    if len(identifiers) != len(expected_counts) or set(identifiers) != set(expected_counts):
        verdict = "UNKNOWN"
    elif any(int(probe["monitor_count"]) > 1 for probe in probes):
        verdict = "FAIL"
    elif any(probe["monitor_count"] != expected_counts[probe["expert"]] for probe in probes):
        verdict = "UNKNOWN"
    else:
        verdict = "PASS"
    return {"writer": "AMRReschedulingEnv", "verdict": verdict,
            "probes": probes, "scope_note": "finite untimed probe; not a global impossibility proof"}


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--full", action="store_true")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--asset-root", type=Path, default=DEFAULT_ASSET_ROOT)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = make_parser().parse_args(argv)
    try:
        out = ensure_external_out_dir(args.out_dir, ROOT)
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "INVALID_OUTPUT_PATH", "error": str(exc)}, ensure_ascii=False))
        return 2

    try:
        static = static_audit(args.asset_root, args.manifest)
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        document = {"schema_version": "stage-j.pdg-duality-audit.v1", "development_only": True,
                    "verdict": "UNKNOWN", "status": "INVALID_INPUT", "error": str(exc),
                    "actuation_enabled": False, "field_acceptance": False, "formal_acceptance": False,
                    "no_T2_claim": True}
        atomic_write_json(out / "pdg_duality_audit.json", document)
        print(json.dumps({"verdict": "UNKNOWN", "out_dir": str(out), "error": str(exc)}, ensure_ascii=False))
        return 2
    document: dict[str, Any] = {"schema_version": "stage-j.pdg-duality-audit.v1", "development_only": True,
                                "actuation_enabled": False, "field_acceptance": False, "formal_acceptance": False,
                                "no_T2_claim": True, "static": static}
    if not args.dry_run:
        try:
            document["physical_probe"] = physical_probe()
        except (ImportError, OSError, ValueError, RuntimeError) as exc:
            document["physical_probe"] = {"writer": "RFMarsEngine", "verdict": "UNKNOWN", "error": str(exc)}
        try:
            document["legacy_probe"] = legacy_probe(out / "launcher", args.asset_root, args.manifest)
        except (ImportError, OSError, ValueError, RuntimeError) as exc:
            document["legacy_probe"] = {"writer": "AMRReschedulingEnv", "verdict": "UNKNOWN", "error": str(exc)}
        verdicts = [document["static"]["verdict"], document["physical_probe"]["verdict"], document["legacy_probe"]["verdict"]]
        document["verdict"] = "FAIL" if "FAIL" in verdicts else "UNKNOWN" if "UNKNOWN" in verdicts else "PASS"
    else:
        document["verdict"] = document["static"]["verdict"]
    atomic_write_json(out / "pdg_duality_audit.json", document)
    print(json.dumps({"verdict": document["verdict"], "out_dir": str(out)}, ensure_ascii=False))
    return 1 if document["verdict"] == "FAIL" else 0


if __name__ == "__main__":
    import sys

    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
