"""Verify and atomically export only the blobs listed in a Stage J manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
import time
from pathlib import Path, PurePosixPath
from typing import Any

from tools.stage_j.inventory_git_assets import (
    SCHEMA_VERSION,
    InventoryError,
    asset_kind,
    is_lfs_pointer,
)

_HEX_40 = re.compile(r"[0-9a-f]{40}\Z")
_SHA_256 = re.compile(r"[0-9a-f]{64}\Z")
_WINDOWS_DEVICES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    "CONIN$",
    "CONOUT$",
    *(f"COM{number}" for number in range(1, 10)),
    *(f"LPT{number}" for number in range(1, 10)),
}


class ExportError(RuntimeError):
    """A manifest, object, or destination failed a safety check."""


def _git_bytes(*args: str) -> bytes:
    for attempt in range(3):
        try:
            completed = subprocess.run(
                ["git", *args], capture_output=True, stdin=subprocess.DEVNULL, check=False
            )
            break
        except OSError as exc:
            if os.name != "nt" or exc.winerror != 6 or attempt == 2:
                raise
            time.sleep(0.02 * (attempt + 1))
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", "replace").strip()
        raise ExportError(f"git {' '.join(args)} failed: {detail or completed.returncode}")
    return completed.stdout


def repository_root() -> Path:
    # This repository tool lives at <root>/tools/stage_j/export_git_assets.py.
    return Path(__file__).resolve().parents[2]


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True


def validate_repository_path(path: Any) -> str:
    """Reject non-portable and escaping manifest paths before using them on disk."""

    if not isinstance(path, str) or not path:
        raise ExportError("asset path must be a non-empty string")
    if "\\" in path or path.startswith(("/", "//")) or PurePosixPath(path).is_absolute():
        raise ExportError(f"absolute path or backslash escape is forbidden: {path!r}")
    if ":" in path:
        raise ExportError(f"drive, UNC, or ADS syntax is forbidden: {path!r}")
    segments = path.split("/")
    if any(segment in {"", ".", ".."} for segment in segments):
        raise ExportError(f"empty, dot, or parent path segment is forbidden: {path!r}")
    for segment in segments:
        if segment.endswith((" ", ".")):
            raise ExportError(f"trailing dot or space is forbidden: {path!r}")
        device_name = segment.split(".", 1)[0].upper()
        if device_name in _WINDOWS_DEVICES:
            raise ExportError(f"reserved Windows device name is forbidden: {path!r}")
    if asset_kind(path) is None:
        raise ExportError(f"path is outside the fixed Stage J asset rules: {path!r}")
    return path


def _has_reparse_point(path: Path) -> bool:
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(info.st_mode):
        return True
    return bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _reject_reparse_chain(out_dir: Path, target: Path) -> None:
    try:
        relative = target.relative_to(out_dir)
    except ValueError as exc:
        raise ExportError(f"destination escapes output root: {target}") from exc
    current = out_dir
    candidates = [current]
    for segment in relative.parts[:-1]:
        current = current / segment
        candidates.append(current)
    candidates.append(target)
    for candidate in candidates:
        if _has_reparse_point(candidate):
            raise ExportError(f"symbolic link, junction, or reparse point is forbidden: {candidate}")


def external_output_directory(value: Path) -> Path:
    """Return an absolute output path and reject every location inside the repository."""

    out_dir = Path(os.path.abspath(os.fspath(value)))
    resolved = out_dir.resolve(strict=False)
    root = repository_root()
    if _is_relative_to(resolved, root):
        raise ExportError(f"output directory must be outside the repository: {value}")
    if _has_reparse_point(out_dir):
        raise ExportError(f"output directory cannot be a link or reparse point: {value}")
    return out_dir


def load_manifest(path: Path) -> dict[str, Any]:
    def reject_constant(value: str) -> None:
        raise ExportError(f"non-finite JSON number is forbidden: {value}")

    try:
        manifest = json.loads(path.read_text(encoding="utf-8"), parse_constant=reject_constant)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ExportError(f"cannot read manifest {path}: {exc}") from exc
    if not isinstance(manifest, dict) or manifest.get("schema_version") != SCHEMA_VERSION:
        raise ExportError(f"manifest schema must be {SCHEMA_VERSION}")
    if not _HEX_40.fullmatch(str(manifest.get("source_commit", ""))):
        raise ExportError("manifest source_commit must be a full lowercase commit ID")
    assets = manifest.get("assets")
    if not isinstance(assets, list) or not assets:
        raise ExportError("manifest assets must be a non-empty list")
    seen: set[str] = set()
    folded: dict[str, str] = {}
    for asset in assets:
        if not isinstance(asset, dict):
            raise ExportError("every asset must be an object")
        path = validate_repository_path(asset.get("path"))
        if path in seen:
            raise ExportError(f"duplicate manifest path: {path}")
        seen.add(path)
        folded_path = path.casefold()
        if folded_path in folded:
            raise ExportError(f"case-insensitive path collision: {folded[folded_path]} and {path}")
        folded[folded_path] = path
        if asset.get("git_type") != "blob" or asset.get("mode") not in {"100644", "100755"}:
            raise ExportError(f"asset is not a regular blob: {path}")
        if not _HEX_40.fullmatch(str(asset.get("blob_oid", ""))):
            raise ExportError(f"invalid blob_oid: {path}")
        size = asset.get("size_bytes")
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise ExportError(f"invalid size_bytes: {path}")
        if not _SHA_256.fullmatch(str(asset.get("sha256", ""))):
            raise ExportError(f"invalid sha256: {path}")
        if asset.get("kind") != asset_kind(path):
            raise ExportError(f"asset kind does not match fixed rules: {path}")
        if not isinstance(asset.get("present_at_baseline"), bool):
            raise ExportError(f"invalid present_at_baseline: {path}")
    return manifest


def _tree_binding(commit: str, path: str) -> tuple[str, str, str]:
    raw = _git_bytes("ls-tree", "-z", commit, "--", path)
    records = [record for record in raw.split(b"\0") if record]
    if len(records) != 1:
        raise ExportError(f"expected exactly one source tree entry for {path}")
    try:
        metadata, encoded_path = records[0].split(b"\t", 1)
        mode, git_type, oid = metadata.decode("ascii").split(" ", 2)
        actual_path = encoded_path.decode("utf-8")
    except (ValueError, UnicodeError) as exc:
        raise ExportError(f"unparseable source tree entry for {path}") from exc
    if actual_path != path:
        raise ExportError(f"tree path mismatch: expected {path}, got {actual_path}")
    return mode, git_type, oid


def verified_blob(commit: str, asset: dict[str, Any]) -> bytes:
    """Bind path to blob in the commit, then verify object type, length, and digest."""

    path = asset["path"]
    mode, git_type, oid = _tree_binding(commit, path)
    if (mode, git_type, oid) != (asset["mode"], "blob", asset["blob_oid"]):
        raise ExportError(
            f"commit/tree binding mismatch for {path}: {(mode, git_type, oid)!r}"
        )
    actual_type = _git_bytes("cat-file", "-t", oid).decode("ascii").strip()
    if actual_type != "blob":
        raise ExportError(f"expected blob for {path}, got {actual_type}")
    size_text = _git_bytes("cat-file", "-s", oid).decode("ascii").strip()
    try:
        object_size = int(size_text)
    except ValueError as exc:
        raise ExportError(f"invalid Git object length for {path}") from exc
    if object_size != asset["size_bytes"]:
        raise ExportError(
            f"length mismatch for {path}: manifest={asset['size_bytes']}, object={object_size}"
        )
    data = _git_bytes("cat-file", "blob", oid)
    if len(data) != asset["size_bytes"]:
        raise ExportError(
            f"incomplete blob for {path}: manifest={asset['size_bytes']}, read={len(data)}"
        )
    actual_hash = hashlib.sha256(data).hexdigest()
    if actual_hash != asset["sha256"]:
        raise ExportError(f"SHA256 mismatch for {path}: {actual_hash}")
    if is_lfs_pointer(data):
        raise ExportError(f"refusing Git LFS pointer: {path}")
    return data


def _atomic_write(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{target.name}.", dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, target)
    except BaseException:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def export_assets(manifest_path: Path, out_dir_value: Path) -> dict[str, Any]:
    manifest = load_manifest(manifest_path)
    out_dir = external_output_directory(out_dir_value)
    commit = manifest["source_commit"]

    # Complete all Git and existing-destination checks before creating any output.
    verified: list[tuple[Path, bytes]] = []
    planned_targets: dict[str, str] = {}
    for asset in manifest["assets"]:
        data = verified_blob(commit, asset)
        target = out_dir.joinpath(*asset["path"].split("/"))
        folded = os.path.normcase(os.fspath(target)).casefold()
        if folded in planned_targets:
            raise ExportError(f"destination path collision: {planned_targets[folded]} and {target}")
        planned_targets[folded] = os.fspath(target)
        _reject_reparse_chain(out_dir, target)
        if target.exists():
            if not target.is_file():
                raise ExportError(f"destination is not a regular file: {target}")
            if target.read_bytes() != data:
                raise ExportError(f"refusing to overwrite different content: {target}")
        verified.append((target, data))

    written = 0
    unchanged = 0
    for target, data in verified:
        _reject_reparse_chain(out_dir, target)
        if target.exists() and target.read_bytes() == data:
            unchanged += 1
            continue
        _atomic_write(target, data)
        written += 1
    return {
        "status": "OK",
        "source_commit": commit,
        "asset_count": len(verified),
        "size_bytes": sum(len(data) for _, data in verified),
        "files_written": written,
        "files_unchanged": unchanged,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        summary = export_assets(args.manifest, args.out_dir)
    except (ExportError, InventoryError, OSError) as exc:
        parser.exit(2, f"export failed: {exc}\n")
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
