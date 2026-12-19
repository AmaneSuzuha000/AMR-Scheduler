from __future__ import annotations

import copy
import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from tools.stage_j import export_git_assets as exporter
from tools.stage_j import inventory_git_assets as inventory

SOURCE_COMMIT = "f1fc1660c863112f4913a009cf218807db59ff0e"
BASELINE_COMMIT = "b3fd2aee4599bcbd6e620f1d56ec5d43a03e2172"
TEXT_PATH = "amr_sched/baselines/policy_registry.py"
BINARY_PATH = "amr_sched/checkpoints/v20/v20_critic_weights.npz"
HISTORICAL_COMPLETION_PATHS = (
    "amr_sched/rl/__init__.py",
    "amr_sched/rl/agent.py",
    "amr_sched/rl/baselines.py",
    "amr_sched/rl/causal_repair_cone.py",
    "amr_sched/rl/cuda_backend.py",
    "amr_sched/rl/env.py",
    "amr_sched/rl/spaces.py",
    "amr_sched/rl/v10_selector.py",
    "amr_sched/rl/v12_controllers.py",
    "amr_sched/rl/v13_controller.py",
    "amr_sched/rl/v19_hetero_constructor.py",
    "amr_sched/rl/v19_hetero_graph.py",
    "amr_sched/rl/v20_najs.py",
    "amr_sched/cvcr/v17_event_smdp.py",
    "amr_sched/coordination/workshop.py",
    "amr_sched/scenarios_v10.py",
    "amr_sched/scenarios_v13_kitting.py",
)
RETAINED_COMPLETION_PATHS = {
    "amr_sched/rl/v19_hetero_constructor.py",
    "amr_sched/rl/v19_hetero_graph.py",
    "amr_sched/rl/v20_najs.py",
}


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def save_manifest(path: Path, manifest: dict) -> Path:
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def real_manifest() -> dict:
    return inventory.build_manifest("f1fc1660", "b3fd2ae")


def test_real_history_blob_and_deterministic_manifest(real_manifest: dict) -> None:
    check(real_manifest["schema_version"] == "stage-j.asset-manifest.v1", "schema")
    check(real_manifest["source_commit"] == SOURCE_COMMIT, "full source commit")
    check(real_manifest["baseline_commit"] == BASELINE_COMMIT, "full baseline commit")
    check(real_manifest["asset_count"] == 63 == len(real_manifest["assets"]), "asset count")
    check(
        real_manifest["total_size_bytes"]
        == sum(asset["size_bytes"] for asset in real_manifest["assets"]),
        "total byte count",
    )
    check(real_manifest["source_tags"] == [], "source tags are resolved, not assumed")
    paths = [asset["path"] for asset in real_manifest["assets"]]
    check(paths == sorted(paths), "deterministic path order")
    check(len(paths) == len(set(paths)), "unique paths")
    text_asset = next(asset for asset in real_manifest["assets"] if asset["path"] == TEXT_PATH)
    check(text_asset["git_type"] == "blob", "real source is a blob")
    check(text_asset["present_at_baseline"] is False, "source absent at baseline")
    data = exporter.verified_blob(SOURCE_COMMIT, text_asset)
    expected = subprocess.run(
        ["git", "cat-file", "blob", text_asset["blob_oid"]],
        capture_output=True,
        stdin=subprocess.DEVNULL,
        check=True,
    ).stdout
    check(data == expected, "byte-for-byte source blob")
    check(hashlib.sha256(data).hexdigest() == text_asset["sha256"], "source SHA256")


def test_expanded_fixed_rules_kinds_and_baseline_presence(real_manifest: dict) -> None:
    assets = real_manifest["assets"]
    by_path = {asset["path"]: asset for asset in assets}
    check(len(by_path) == 63, "expanded unique asset set")
    check(sum(asset["kind"] == "source" for asset in assets) == 29, "source count")
    check(
        all(path in by_path for path in HISTORICAL_COMPLETION_PATHS),
        "all 17 requested historical paths are covered",
    )
    check(
        all(
            by_path[path]["kind"] == "source" and not by_path[path]["present_at_baseline"]
            for path in HISTORICAL_COMPLETION_PATHS
        ),
        "requested historical paths are source assets absent at baseline",
    )
    check(
        len(set(HISTORICAL_COMPLETION_PATHS) - RETAINED_COMPLETION_PATHS) == 14,
        "14 paths are new; three requested RL paths were already inventoried",
    )
    check(
        by_path["amr_sched/rl/causal_repair_cone.py"]["git_type"] == "blob",
        "causal repair cone is bound to a historical blob",
    )
    check(sum(asset["kind"] == "checkpoint" for asset in assets) == 24, "checkpoint count")
    check(
        sum(asset["kind"] == "training_script" for asset in assets) == 10,
        "training script count",
    )
    check(
        sum(path.startswith("amr_sched/baselines/") for path in by_path) == 12,
        "all historical baseline sources",
    )
    check(
        sum(path.startswith("amr_sched/checkpoints/baselines_2026/") for path in by_path) == 12,
        "all historical baseline checkpoints",
    )
    for path in inventory.TRAINING_SCRIPT_PATHS:
        check(by_path[path]["kind"] == "training_script", f"training rule: {path}")
    graph = by_path["amr_sched/rl/v19_hetero_graph.py"]
    check(graph["kind"] == "source" and not graph["present_at_baseline"], "V19 graph source")
    workshop = by_path[inventory.CHECKPOINT_PATHS[0]]
    check(workshop["kind"] == "checkpoint" and not workshop["present_at_baseline"], "Track R")
    retained = by_path["amr_sched/checkpoints/baselines_2026/ijcai26_choi_pgmpo.npz"]
    check(retained["present_at_baseline"] is True, "retained PGMPO NPZ")
    present = [asset["path"] for asset in assets if asset["present_at_baseline"]]
    check(present == [retained["path"]], "only the retained checkpoint is present at baseline")
    with pytest.raises(exporter.ExportError):
        exporter.validate_repository_path("amr_sched/checkpoints/track_r/route_b_kinematic_ppo.npz")


@pytest.mark.parametrize(
    "missing_path", ["experiments/train_v19_bc.py", "amr_sched/rl/causal_repair_cone.py"]
)
def test_inventory_missing_required_path_fails_closed(
    monkeypatch: pytest.MonkeyPatch, missing_path: str
) -> None:
    real_tree_entries = inventory._tree_entries

    def missing_script(commit: str) -> dict[str, dict[str, str]]:
        entries = real_tree_entries(commit)
        if commit == SOURCE_COMMIT:
            entries.pop(missing_path)
        return entries

    monkeypatch.setattr(inventory, "_tree_entries", missing_script)
    with pytest.raises(inventory.InventoryError, match="missing required"):
        inventory.build_manifest(SOURCE_COMMIT, BASELINE_COMMIT)


def test_inventory_lfs_pointer_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    pointer = b"version https://git-lfs.github.com/spec/v1\r\noid sha256:" + b"0" * 64
    real_git = inventory._git_bytes

    def fake_git(*args: str) -> bytes:
        if args[:2] == ("cat-file", "blob"):
            return pointer
        if args[:2] == ("cat-file", "-s"):
            return str(len(pointer)).encode("ascii")
        return real_git(*args)

    monkeypatch.setattr(inventory, "_git_bytes", fake_git)
    with pytest.raises(inventory.InventoryError, match="LFS"):
        inventory.build_manifest(SOURCE_COMMIT, BASELINE_COMMIT)


def test_binary_roundtrip_and_idempotent_export(tmp_path: Path, real_manifest: dict) -> None:
    manifest_path = save_manifest(tmp_path / "manifest.json", real_manifest)
    out_dir = tmp_path / "export"
    first = exporter.export_assets(manifest_path, out_dir)
    check(first["asset_count"] == 63 and first["files_written"] == 63, "initial export")
    binary_asset = next(asset for asset in real_manifest["assets"] if asset["path"] == BINARY_PATH)
    exported = out_dir.joinpath(*BINARY_PATH.split("/")).read_bytes()
    check(exported.startswith(b"PK"), "NPZ zip signature survives binary export")
    check(len(exported) == binary_asset["size_bytes"], "binary length")
    check(hashlib.sha256(exported).hexdigest() == binary_asset["sha256"], "binary SHA256")
    second = exporter.export_assets(manifest_path, out_dir)
    check(second["files_written"] == 0, "idempotence performs no writes")
    check(second["files_unchanged"] == 63, "all unchanged files recognized")
    exported_paths = {
        path.relative_to(out_dir).as_posix() for path in out_dir.rglob("*") if path.is_file()
    }
    check(exported_paths == {asset["path"] for asset in real_manifest["assets"]}, "exact file set")
    for asset in real_manifest["assets"]:
        data = out_dir.joinpath(*asset["path"].split("/")).read_bytes()
        check(len(data) == asset["size_bytes"], f"exported length: {asset['path']}")
        check(hashlib.sha256(data).hexdigest() == asset["sha256"], f"exported hash: {asset['path']}")


@pytest.mark.parametrize("mutation", ["commit", "blob", "length", "hash"])
def test_commit_blob_length_and_hash_mismatch(
    tmp_path: Path, real_manifest: dict, mutation: str
) -> None:
    manifest = copy.deepcopy(real_manifest)
    if mutation == "commit":
        manifest["source_commit"] = BASELINE_COMMIT
    else:
        asset = manifest["assets"][0]
        if mutation == "blob":
            asset["blob_oid"] = real_manifest["assets"][1]["blob_oid"]
        elif mutation == "length":
            asset["size_bytes"] += 1
        else:
            asset["sha256"] = "0" * 64
    path = save_manifest(tmp_path / f"{mutation}.json", manifest)
    with pytest.raises(exporter.ExportError):
        exporter.export_assets(path, tmp_path / f"out-{mutation}")


@pytest.mark.parametrize(
    "path",
    [
        "../outside",
        "/absolute/path",
        "C:/drive/path",
        "amr_sched/checkpoints/v19/../escape",
        "amr_sched/checkpoints/v19\\escape",
        "amr_sched/checkpoints/v19/file.bin:stream",
        "amr_sched/checkpoints/v19/CON",
        "amr_sched/checkpoints/v19/trailing.",
        "amr_sched/checkpoints/v19//empty",
        "unrelated/tree/file.py",
    ],
)
def test_path_escape_and_windows_name_rejection(path: str) -> None:
    with pytest.raises(exporter.ExportError):
        exporter.validate_repository_path(path)


def test_duplicate_and_case_colliding_paths(tmp_path: Path, real_manifest: dict) -> None:
    duplicate = copy.deepcopy(real_manifest)
    duplicate["assets"].append(copy.deepcopy(duplicate["assets"][0]))
    with pytest.raises(exporter.ExportError, match="duplicate"):
        exporter.load_manifest(save_manifest(tmp_path / "duplicate.json", duplicate))

    collision = copy.deepcopy(real_manifest)
    original = next(asset for asset in collision["assets"] if asset["path"] == BINARY_PATH)
    colliding = copy.deepcopy(original)
    colliding["path"] = colliding["path"].replace("v20_critic_weights", "V20_CRITIC_WEIGHTS")
    collision["assets"] = [original, colliding]
    with pytest.raises(exporter.ExportError, match="collision"):
        exporter.load_manifest(save_manifest(tmp_path / "collision.json", collision))


def test_lfs_pointer_rejected_before_write(
    tmp_path: Path, real_manifest: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest = copy.deepcopy(real_manifest)
    manifest["assets"] = [manifest["assets"][0]]
    pointer = (
        b"version https://git-lfs.github.com/spec/v1\n"
        b"oid sha256:" + b"0" * 64 + b"\nsize 123\n"
    )
    asset = manifest["assets"][0]
    asset["size_bytes"] = len(pointer)
    asset["sha256"] = hashlib.sha256(pointer).hexdigest()
    real_git = exporter._git_bytes

    def fake_git(*args: str) -> bytes:
        if args[:2] == ("cat-file", "blob"):
            return pointer
        if args[:2] == ("cat-file", "-s"):
            return str(len(pointer)).encode("ascii")
        return real_git(*args)

    monkeypatch.setattr(exporter, "_git_bytes", fake_git)
    path = save_manifest(tmp_path / "lfs.json", manifest)
    with pytest.raises(exporter.ExportError, match="LFS"):
        exporter.export_assets(path, tmp_path / "out")
    check(not (tmp_path / "out").exists(), "no partial export after validation failure")


def test_overwrite_different_content_and_repo_output_rejected(
    tmp_path: Path, real_manifest: dict
) -> None:
    manifest_path = save_manifest(tmp_path / "manifest.json", real_manifest)
    out_dir = tmp_path / "out"
    exporter.export_assets(manifest_path, out_dir)
    target = out_dir.joinpath(*TEXT_PATH.split("/"))
    target.write_bytes(b"different")
    with pytest.raises(exporter.ExportError, match="overwrite"):
        exporter.export_assets(manifest_path, out_dir)
    with pytest.raises(exporter.ExportError, match="outside"):
        exporter.export_assets(manifest_path, Path("docs/research/stage_j/forbidden-export"))


def test_reparse_point_is_rejected(
    tmp_path: Path, real_manifest: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest = copy.deepcopy(real_manifest)
    manifest["assets"] = [manifest["assets"][0]]
    path = save_manifest(tmp_path / "manifest.json", manifest)
    monkeypatch.setattr(exporter, "_has_reparse_point", lambda candidate: candidate.name == "amr_sched")
    with pytest.raises(exporter.ExportError, match="reparse"):
        exporter.export_assets(path, tmp_path / "out")
