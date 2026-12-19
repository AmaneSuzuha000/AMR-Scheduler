"""Run the Stage J+ J-D gate with isolated raw-t0 selector timing evidence."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from amr_sched.stage_j.complementarity import (
    TIMING_SAMPLES,
    TIMING_WARMUP_RUNS,
    analyze,
    prepare_instances,
    rows_identity,
    selector_implementation_identity,
)
from amr_sched.stage_j.expert_pool import (
    DEFAULT_ASSET_ROOT,
    DEFAULT_MANIFEST,
    atomic_write_json,
    ensure_external_out_dir,
    repo_head,
    stage_isolated_launcher,
)

ROOT = Path(__file__).resolve().parents[2]


def load_jc_input(input_dir: Path) -> tuple[list[dict[str, Any]], str]:
    raw = (input_dir / "jc_results.json").read_bytes()
    data = json.loads(raw.decode("utf-8-sig"), parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
    if not isinstance(data, dict) or data.get("schema_version") != "stage-j.wave2.v1" or not isinstance(data.get("rows"), list):
        raise ValueError("J-C input must be a stage-j.wave2.v1 result document")
    if data.get("status") != "COMPLETE":
        raise ValueError("J-C input must have COMPLETE status")
    return data["rows"], hashlib.sha256(raw).hexdigest()


def load_rows(input_dir: Path) -> list[dict[str, Any]]:
    return load_jc_input(input_dir)[0]


def measure_selector_timing(
    rows: list[dict[str, Any]], jc_input_sha256: str, out_dir: Path, *,
    asset_root: Path = DEFAULT_ASSET_ROOT, manifest: Path = DEFAULT_MANIFEST,
) -> dict[str, Any]:
    instances, errors = prepare_instances(rows)
    if errors or len(instances) != 60:
        raise ValueError(f"selector timing requires complete J-C evidence: {errors}")
    launcher = stage_isolated_launcher(
        out_dir / "selector_timing_launcher", ROOT / "tools" / "stage_j" / "legacy_worker.py", repo_head(ROOT),
        timeout_s=300.0, max_output_bytes=64 * 1024 * 1024,
        original_asset_root=asset_root, original_manifest_path=manifest,
    )
    response = launcher.run("measure_selector_t0", {
        "rows": rows, "jc_input_sha256": jc_input_sha256, "jc_rows_sha256": rows_identity(rows),
        "implementation": selector_implementation_identity(),
    })
    if response.status != "OK" or not isinstance(response.payload, dict):
        raise RuntimeError(f"isolated selector timing failed: {response.error}")
    return dict(response.payload)


def _failure_document(reason: str, error: str, *, jc_input_sha256: str | None = None) -> dict[str, Any]:
    return {
        "schema_version": "stage-j.complementarity.v1", "decision": "STOP_AT_FIXED_OR_RULE",
        "complete": False, "gate_reasons": [reason], "error": error, "jc_input_sha256": jc_input_sha256,
        "bootstrap_samples": 10_000, "bootstrap_valid_draws": 0,
        "bootstrap_seed": 91777, "bootstrap_rng": "numpy.random.PCG64",
        "selector_timing_scope": "isolated_raw_t0_feature_extraction_transform_and_knn",
        "physical_safety_shield": "UNKNOWN", "evaluation_scope": "SCOPED_DIAGNOSTIC",
        "actuation_enabled": False, "field_acceptance": False, "formal_acceptance": False, "no_T2_claim": True,
    }


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--bootstrap-samples", type=int, default=10000)
    parser.add_argument("--asset-root", type=Path, default=DEFAULT_ASSET_ROOT)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = make_parser()
    args = parser.parse_args(argv)
    if args.bootstrap_samples != 10_000:
        parser.error("--bootstrap-samples must be exactly 10000")
    try:
        out = ensure_external_out_dir(args.out_dir, ROOT)
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "INVALID_OUTPUT_PATH", "error": str(exc)}, ensure_ascii=False))
        return 2
    if args.dry_run:
        document = {
            "schema_version": "stage-j.jd-plan.v1", "status": "DRY_RUN", "bootstrap_samples": 10_000,
            "bootstrap_seed": 91777, "bootstrap_rng": "numpy.random.PCG64", "input_dir": str(args.input_dir),
            "selector_timing_operation": "measure_selector_t0", "selector_timing_sample_count": TIMING_SAMPLES,
            "selector_timing_warmup_runs": TIMING_WARMUP_RUNS,
            "selector_timing_scope": "isolated_raw_t0_feature_extraction_transform_and_knn",
            "topology_timing_scope": "fitted_topology_rule_lookup_only",
            "actuation_enabled": False, "field_acceptance": False, "formal_acceptance": False, "no_T2_claim": True,
        }
    else:
        input_sha: str | None = None
        try:
            rows, input_sha = load_jc_input(args.input_dir)
            instances, errors = prepare_instances(rows)
            if errors or len(instances) != 60:
                document = analyze(rows, bootstrap_samples=10_000, jc_input_sha256=input_sha)
                document["jc_input_sha256"] = input_sha
                document["jc_rows_sha256"] = rows_identity(rows)
            else:
                evidence = measure_selector_timing(rows, input_sha, out, asset_root=args.asset_root, manifest=args.manifest)
                current_sha = hashlib.sha256((args.input_dir / "jc_results.json").read_bytes()).hexdigest()
                if current_sha != input_sha:
                    raise ValueError("J-C input changed while selector timing was measured")
                timing_path = out / "jd_selector_timing.json"
                atomic_write_json(timing_path, evidence)
                document = analyze(rows, bootstrap_samples=10_000, timing_evidence=evidence, jc_input_sha256=input_sha)
                document["selector_timing_file_sha256"] = hashlib.sha256(timing_path.read_bytes()).hexdigest()
                document["selector_timing_file"] = timing_path.name
        except RuntimeError as exc:
            document = _failure_document("selector_timing_unavailable", str(exc), jc_input_sha256=input_sha)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            document = _failure_document("invalid_input", str(exc), jc_input_sha256=input_sha)
    atomic_write_json(out / "jd_complementarity.json", document)
    decision = document.get("decision")
    if not isinstance(decision, str) or not decision:
        decision = document.get("status", "INVALID")
    print(json.dumps({"decision": decision, "out_dir": str(out)}, ensure_ascii=False))
    return 0 if document.get("decision") == "PASS_TO_JE" or args.dry_run else 1


if __name__ == "__main__":
    raise SystemExit(main())
