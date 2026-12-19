from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import sys
from pathlib import Path

import pytest

from amr_sched.stage_j.legacy_adapter import LegacyAdapter, LegacyRequest
from tools.stage_j import recompute_legacy_results as legacy


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


@pytest.fixture(scope="module")
def recomputed() -> dict:
    return legacy.recompute()


def test_real_denominators_pairing_statistics_and_hashes(recomputed: dict) -> None:
    datasets = recomputed["datasets"]
    expected = {"G3": 1440, "G5": 1440, "G4": 576, "G2": 450}
    for name, count in expected.items():
        result = datasets[name]
        check(result["raw_denominator"] == count, f"{name} raw denominator")
        check(result["row_count_delta"] == 0, f"{name} expected row count")
        check(result["failed_count"] == 0, f"{name} observed failures")
        check(result["duplicate_cell_count"] == 0, f"{name} duplicate pairs")
        check(result["missing_pair_count"] == 0, f"{name} missing pairs")
        check(result["unique_cell_count"] == count, f"{name} unique cells")
        check(result["group_count_delta"] == 0, f"{name} groups")
    check(recomputed["combined_G3_G5"]["raw_denominator"] == 2880, "separate G3+G5 total")
    check(recomputed["actuation_enabled"] is False, "actuation remains disabled")
    for name, input_info in recomputed["inputs"].items():
        raw = Path(input_info["path"]).read_bytes()
        check(hashlib.sha256(raw).hexdigest() == input_info["sha256"], f"{name} input hash")
    metric = datasets["G3"]["by_group"]["V19_ADAPTIVE_RL"]["metrics"]["net_obj"]
    check(metric["raw_denominator"] == 120 and metric["valid_count"] == 120, "policy denominator")
    for field in ("mean", "standard_deviation", "p50", "p90", "p95", "p99", "cvar95"):
        check(math.isfinite(metric[field]), f"finite {field}")
    for name in ("G3", "G5", "G4"):
        check(datasets[name]["churn_recompute"]["mismatch_count"] == 0, f"{name} churn identity")
    check(datasets["G2"]["churn_recompute"]["status"] == "UNAVAILABLE", "G2 churn unavailable")


def test_g2_legacy_actual_delta_and_json_levels(recomputed: dict) -> None:
    comparison = recomputed["datasets"]["G2"]["legacy_aggregate_comparison"]
    check(comparison["summary"]["status"] == "OK", "summary compared")
    for arm, fields in comparison["summary"]["by_arm"].items():
        for field, values in fields.items():
            check(values["status"] == "OK", f"{arm}/{field} comparison")
            check(values["within_two_decimal_source_rounding"], f"{arm}/{field} rounding delta")
    pairwise = comparison["pairwise"]["by_pair"]["B_seq_strong"]["H7_m0_bnb"]
    wtl = pairwise["weighted_tardiness_s"]["wtl"]
    check(wtl["actual"] == "50W/22T/3L", "raw tardiness WTL recomputation")
    check(wtl["legacy"] == "70W/0T/5L" and not wtl["matches"], "lexicographic definition delta")
    check("lexicographic" in comparison["pairwise"]["definition_difference"], "documented delta")
    check(pairwise["weighted_tardiness_s"]["paired_valid_count"] == 75, "paired denominator")
    check(set(recomputed["datasets"]) == {"G2", "G3", "G4", "G5"}, "dataset JSON level")
    encoded = json.dumps(recomputed, allow_nan=False)
    check("NaN" not in encoded and "Infinity" not in encoded, "finite JSON")


def test_cvar95_small_sample_and_direction() -> None:
    check(legacy.empirical_cvar95([4.0]) == 4.0, "single-observation CVaR")
    check(legacy.empirical_cvar95(list(range(1, 21))) == 20.0, "one worst cost at n=20")
    expected = pytest.approx((30.0 + 0.5 * 29.0) / 1.5)
    check(legacy.empirical_cvar95(list(range(1, 31))) == expected, "fractional boundary weight")
    check(legacy.empirical_cvar95(list(range(1, 21)), legacy.BENEFIT) == 1.0, "benefit tail")
    check(legacy.percentile([1.0, 2.0, 3.0, 4.0], 0.5) == 2.5, "linear P50")
    with pytest.raises(ValueError):
        legacy.empirical_cvar95([], legacy.COST)


def synthetic_g3_csv() -> str:
    fields = sorted(legacy.REQUIRED_COLUMNS["G3"])
    rows = [
        {"policy": "A", "episode_key": "ep1", "audit_passed": "True", "net_obj": "1"},
        {"policy": "A", "episode_key": "ep2", "audit_passed": "False", "net_obj": ""},
        {"policy": "B", "episode_key": "ep1", "audit_passed": "True", "net_obj": "3"},
        {"policy": "B", "episode_key": "ep1", "audit_passed": "True", "net_obj": "4"},
    ]
    for row in rows:
        for field in fields:
            row.setdefault(field, "0")
        row["churn"] = "2"
        row["churn_cost"] = "30"
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def test_failed_rows_retained_and_missing_or_duplicate_pairs_reported() -> None:
    result = legacy.analyze_csv("G3", synthetic_g3_csv())
    check(result["raw_denominator"] == 4 and result["failed_count"] == 1, "failure retained")
    check(result["unique_cell_count"] == 3, "unique group/pair cells")
    check(result["duplicate_cell_count"] == 1, "duplicate reported")
    check(result["missing_pair_count"] == 1, "missing pair reported")
    check(result["missing_pairs"] == [{"group": "B", "pair_key": "ep2"}], "missing identity")
    group_a = result["by_group"]["A"]
    check(group_a["raw_denominator"] == 2 and group_a["failed_count"] == 1, "group denominator")
    metric = group_a["metrics"]["net_obj"]
    check(metric["valid_count"] == 1 and metric["missing_or_nonfinite_count"] == 1, "valid count")
    check(metric["mean"] == 1.0 and metric["imputation"] == "NONE", "no failed zero imputation")
    unavailable = legacy.summarize_metric([{"x": "NaN"}], "x", legacy.COST, "unit")
    check(unavailable["status"] == "UNAVAILABLE", "NaN is not emitted as a statistic")
    json.dumps(unavailable, allow_nan=False)


def test_external_recomputed_report_roundtrip(tmp_path: Path, recomputed: dict) -> None:
    destination = legacy.write_report(recomputed, tmp_path / "report")
    loaded = json.loads(destination.read_text(encoding="utf-8"))
    check(loaded["schema_version"] == legacy.SCHEMA_VERSION, "report schema")
    check(loaded["datasets"]["G4"]["raw_denominator"] == 576, "report hierarchy")
    with pytest.raises(legacy.ExportError, match="outside"):
        legacy.write_report(recomputed, Path("docs/research/stage_j/forbidden-results"))


def make_worker_assets(root: Path) -> Path:
    asset = root / "amr_sched/checkpoints/v19/probe.bin"
    asset.parent.mkdir(parents=True)
    data = b"legacy probe bytes\x00\xff"
    asset.write_bytes(data)
    manifest = {
        "schema_version": "stage-j.asset-manifest.v1",
        "source_commit": "1" * 40,
        "assets": [
            {
                "path": "amr_sched/checkpoints/v19/probe.bin",
                "size_bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        ],
    }
    manifest_path = root / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    worker = root / "worker.py"
    worker.write_text(
        """import json, sys, time
request = json.load(sys.stdin)
operation = request['operation']
if operation == 'sleep':
    time.sleep(request['payload']['seconds'])
if operation == 'exit':
    sys.stderr.write('deliberate worker failure')
    raise SystemExit(7)
if operation == 'bad':
    print('{not json')
    raise SystemExit(0)
payload = {'operation': operation, 'actuation': request['actuation_enabled']}
if operation == 'large':
    payload['text'] = 'x' * 2000
response = {'schema_version': 'stage-j.legacy-result.v1', 'status': 'OK',
            'payload': payload, 'error': None}
print(json.dumps(response))
""",
        encoding="utf-8",
    )
    return manifest_path


def adapter_for(root: Path, **kwargs) -> LegacyAdapter:
    manifest = make_worker_assets(root)
    return LegacyAdapter(
        asset_root=root,
        manifest_path=manifest,
        worker_entry=root / "worker.py",
        python_executable=sys.executable,
        **kwargs,
    )


def test_subprocess_probe_preserves_main_process(tmp_path: Path) -> None:
    adapter = adapter_for(tmp_path)
    before_path = list(sys.path)
    before_modules = set(sys.modules)
    result = adapter.probe()
    check(result.status == "OK", f"probe failed: {result.to_dict()}")
    check(result.payload["operation"] == "probe", "structured worker response")
    check(result.payload["actuation"] is False, "actuation protocol")
    check(sys.path == before_path, "main sys.path unchanged")
    check(set(sys.modules) == before_modules, "main sys.modules unchanged")


def test_default_adapter_and_missing_dependency_are_unavailable(tmp_path: Path) -> None:
    before_path = list(sys.path)
    before_modules = set(sys.modules)
    result = LegacyAdapter().probe()
    check(result.status == "UNAVAILABLE", "default has no implicit legacy imports")
    check("asset_root" in result.error["details"]["missing"], "configuration is explicit")
    missing = LegacyAdapter(
        asset_root=tmp_path,
        manifest_path=tmp_path / "missing-manifest",
        worker_entry=tmp_path / "missing-worker",
    )
    check(missing.probe().status == "UNAVAILABLE", "missing dependencies reported")
    check(sys.path == before_path and set(sys.modules) == before_modules, "no process pollution")


def test_worker_failure_timeout_output_limit_and_asset_mismatch(tmp_path: Path) -> None:
    adapter = adapter_for(tmp_path, timeout_s=0.15)
    failed = adapter.run(LegacyRequest("exit"))
    check(failed.status == "ERROR" and failed.error["type"] == "worker_exit", "nonzero exit")
    check(failed.error["details"]["exit_code"] == 7, "exit code preserved")
    timed_out = adapter.run(LegacyRequest("sleep", {"seconds": 2}))
    check(timed_out.status == "ERROR" and timed_out.error["type"] == "worker_timeout", "timeout")
    malformed = adapter.run(LegacyRequest("bad"))
    check(malformed.status == "ERROR", "malformed JSON rejected")

    limited_root = tmp_path / "limited"
    limited = adapter_for(limited_root, max_output_bytes=100)
    limited_result = limited.run(LegacyRequest("large"))
    check(limited_result.status == "ERROR", "oversized stdout rejected")
    check(limited_result.error["type"] == "output_limit", "output limit reason")

    mismatched_root = tmp_path / "mismatch"
    mismatched = adapter_for(mismatched_root)
    target = mismatched_root / "amr_sched/checkpoints/v19/probe.bin"
    target.write_bytes(b"tampered")
    mismatch = mismatched.probe()
    check(mismatch.status == "ERROR", "changed assets rejected")
    check(mismatch.error["type"] == "asset_verification_failed", "hash mismatch reason")
