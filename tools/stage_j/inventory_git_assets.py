"""Inventory the pinned Stage J legacy blobs without checking out historical trees."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "stage-j.asset-manifest.v1"
SOURCE_PATHS = (
    "amr_sched/baselines/policy_registry.py",
    "amr_sched/baselines/ma_trans_asc26.py",
    "amr_sched/cvcr/v17_event_smdp.py",
    "amr_sched/coordination/workshop.py",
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
    "amr_sched/scenarios_v10.py",
    "amr_sched/scenarios_v13_kitting.py",
)
SOURCE_PREFIXES = ("amr_sched/baselines/", "amr_sched/rl/")
CHECKPOINT_PATHS = ("amr_sched/checkpoints/track_r/v19_no_prod_comm_workshop.npz",)
CHECKPOINT_PREFIXES = (
    "amr_sched/checkpoints/baselines_2026/",
    "amr_sched/checkpoints/v19/",
    "amr_sched/checkpoints/v20/",
)
TRAINING_SCRIPT_PATHS = (
    "experiments/train_v19_bc.py",
    "experiments/train_v19_rl.py",
    "experiments/train_2026_rl_competitors.py",
    "experiments/train_dfjspt_hmarl_ijpr25.py",
    "experiments/v20_audit/critic_model.py",
    "experiments/v20_audit/v20_c_train_and_eval.py",
    "experiments/v20_audit/v20_d_train_and_eval.py",
    "experiments/v20_1_closure/pdg2_escape.py",
    "experiments/v20_1_closure/pdg2_monitor.py",
    "experiments/v20_1_closure/exp4_neural_prior_search.py",
)
EXACT_PATHS = SOURCE_PATHS + CHECKPOINT_PATHS + TRAINING_SCRIPT_PATHS
OBJECT_RULES = EXACT_PATHS + SOURCE_PREFIXES + CHECKPOINT_PREFIXES
_HEX_40 = re.compile(r"[0-9a-f]{40}\Z")
_LFS_PREFIX = b"version https://git-lfs.github.com/spec/v1"


class InventoryError(RuntimeError):
    """A Git object or inventory invariant failed validation."""


def asset_kind(path: str) -> str | None:
    """Return the fixed-rule asset kind, or None for an out-of-scope path."""

    if path in SOURCE_PATHS or path.startswith(SOURCE_PREFIXES):
        return "source"
    if path in CHECKPOINT_PATHS or path.startswith(CHECKPOINT_PREFIXES):
        return "checkpoint"
    if path in TRAINING_SCRIPT_PATHS:
        return "training_script"
    return None


def _git_bytes(*args: str) -> bytes:
    # CPython 3.14 on Windows can transiently report WinError 6 while cloning a
    # capture pipe after a rapid sequence of short-lived Git processes.
    for attempt in range(3):
        try:
            completed = subprocess.run(
                ["git", *args],
                capture_output=True,
                stdin=subprocess.DEVNULL,
                check=False,
            )
            break
        except OSError as exc:
            if os.name != "nt" or exc.winerror != 6 or attempt == 2:
                raise
            time.sleep(0.02 * (attempt + 1))
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", "replace").strip()
        raise InventoryError(f"git {' '.join(args)} failed: {detail or completed.returncode}")
    return completed.stdout


def _commit_id(revision: str) -> str:
    value = _git_bytes("rev-parse", "--verify", f"{revision}^{{commit}}").decode("ascii").strip()
    if not _HEX_40.fullmatch(value):
        raise InventoryError(f"not a full commit object ID: {value!r}")
    return value


def is_lfs_pointer(data: bytes) -> bool:
    """Recognize the canonical Git LFS pointer header, including CRLF input."""

    return data.splitlines()[0].startswith(_LFS_PREFIX) if data.splitlines() else False


def _tree_entries(commit: str) -> dict[str, dict[str, str]]:
    raw = _git_bytes("ls-tree", "-r", "-z", commit, "--", *OBJECT_RULES)
    entries: dict[str, dict[str, str]] = {}
    for record in raw.split(b"\0"):
        if not record:
            continue
        try:
            metadata, path_bytes = record.split(b"\t", 1)
            mode, git_type, oid = metadata.decode("ascii").split(" ", 2)
            path = path_bytes.decode("utf-8")
        except (ValueError, UnicodeError) as exc:
            raise InventoryError("unparseable git ls-tree record") from exc
        if path in entries:
            raise InventoryError(f"duplicate tree path: {path}")
        if asset_kind(path) is None:
            raise InventoryError(f"path outside fixed inventory rules: {path}")
        entries[path] = {"mode": mode, "git_type": git_type, "blob_oid": oid}
    return entries


def _tags_at(commit: str) -> list[str]:
    raw = _git_bytes("tag", "--points-at", commit)
    return sorted(line for line in raw.decode("utf-8").splitlines() if line)


def build_manifest(commit: str, baseline: str) -> dict[str, Any]:
    """Read, hash, and bind all fixed-rule assets to two immutable commit IDs."""

    source_commit = _commit_id(commit)
    baseline_commit = _commit_id(baseline)
    source_tree = _tree_entries(source_commit)
    baseline_tree = _tree_entries(baseline_commit)

    missing = [path for path in EXACT_PATHS if path not in source_tree]
    missing.extend(
        prefix
        for prefix in SOURCE_PREFIXES + CHECKPOINT_PREFIXES
        if not any(path.startswith(prefix) for path in source_tree)
    )
    if missing:
        raise InventoryError(f"missing required source paths or checkpoint directories: {missing}")

    assets: list[dict[str, Any]] = []
    for path in sorted(source_tree):
        entry = source_tree[path]
        mode = entry["mode"]
        oid = entry["blob_oid"]
        if entry["git_type"] != "blob" or mode not in {"100644", "100755"}:
            raise InventoryError(
                f"refusing non-regular-blob asset {path}: mode={mode}, type={entry['git_type']}"
            )
        if not _HEX_40.fullmatch(oid):
            raise InventoryError(f"invalid blob object ID for {path}: {oid!r}")
        object_type = _git_bytes("cat-file", "-t", oid).decode("ascii").strip()
        if object_type != "blob":
            raise InventoryError(f"object type mismatch for {path}: {object_type}")
        size_text = _git_bytes("cat-file", "-s", oid).decode("ascii").strip()
        try:
            object_size = int(size_text)
        except ValueError as exc:
            raise InventoryError(f"invalid object length for {path}: {size_text!r}") from exc
        data = _git_bytes("cat-file", "blob", oid)
        if len(data) != object_size:
            raise InventoryError(f"incomplete blob {path}: expected {object_size}, got {len(data)}")
        if is_lfs_pointer(data):
            raise InventoryError(f"refusing Git LFS pointer: {path}")
        kind = asset_kind(path)
        if kind is None:
            raise InventoryError(f"path outside fixed inventory rules: {path}")
        assets.append(
            {
                "path": path,
                "mode": mode,
                "git_type": "blob",
                "blob_oid": oid,
                "size_bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "kind": kind,
                "present_at_baseline": path in baseline_tree,
            }
        )

    return {
        "schema_version": SCHEMA_VERSION,
        "source_commit": source_commit,
        "baseline_commit": baseline_commit,
        "source_tags": _tags_at(source_commit),
        "baseline_tags": _tags_at(baseline_commit),
        "path_rules": {
            "source_paths": list(SOURCE_PATHS),
            "source_prefixes": list(SOURCE_PREFIXES),
            "checkpoint_paths": list(CHECKPOINT_PATHS),
            "checkpoint_prefixes": list(CHECKPOINT_PREFIXES),
            "training_script_paths": list(TRAINING_SCRIPT_PATHS),
        },
        "asset_count": len(assets),
        "total_size_bytes": sum(asset["size_bytes"] for asset in assets),
        "assets": assets,
    }


def write_manifest(manifest: dict[str, Any], destination: Path) -> None:
    """Atomically write deterministic JSON after the complete inventory succeeds."""

    destination.parent.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    fd, temporary_name = tempfile.mkstemp(prefix=f".{destination.name}.", dir=destination.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, destination)
    except BaseException:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        manifest = build_manifest(args.commit, args.baseline)
        write_manifest(manifest, args.manifest)
    except (InventoryError, OSError) as exc:
        parser.exit(2, f"inventory failed: {exc}\n")
    print(
        json.dumps(
            {
                "status": "OK",
                "source_commit": manifest["source_commit"],
                "baseline_commit": manifest["baseline_commit"],
                "asset_count": manifest["asset_count"],
                "total_size_bytes": manifest["total_size_bytes"],
                "manifest": args.manifest.as_posix(),
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
