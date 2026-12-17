"""Fail-closed preregistration and checkpoint custody for Stage H TTQ.

This module contains no simulator imports.  Preparing a manifest therefore cannot
materialize a workload or execute a case.  Confirmation outputs and manifests must
live outside the repository; development/smoke cases do not use this machinery.
"""

from __future__ import annotations

import json
import os
import platform
import stat
import subprocess
import sys
import tempfile
import time
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

MANIFEST_SCHEMA = "stage-h1h2-dynamic-ttq-manifest/2"
LEDGER_SCHEMA = "stage-h1h2-dynamic-ttq-ledger/2"
THREAD_VARIABLES = (
    "OPENBLAS_NUM_THREADS",
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
)
DEVELOPMENT_SEED_RANGES = (
    (13100, 13600, "Stage H ablation 13101 blocks"),
    (61100, 61600, "legacy Stage H holdout 61101 blocks"),
    (71000, 72000, "Stage H EXEC-ADG 71001 blocks"),
    (82100, 82600, "Stage H J-MULTI smoke 82101 blocks"),
    (83101, 83103, "Stage H EXEC-ADG smoke seeds"),
)


class ProtocolError(RuntimeError):
    """A custody, identity, or completeness contract was violated."""


def canonical_bytes(payload: Any) -> bytes:
    """Canonical UTF-8 JSON; NaN and non-string mapping keys fail closed."""

    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def canonical_sha256(payload: Any) -> str:
    return sha256(canonical_bytes(payload)).hexdigest()


def file_sha256(path: Path) -> str:
    return sha256(Path(path).read_bytes()).hexdigest()


def _unique_object(pairs: Sequence[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ProtocolError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def read_json_strict(path: Path) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_unique_object)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ProtocolError(f"Cannot read strict UTF-8 JSON: {path}: {exc}") from exc


def validate_seed_plan(plan: Any, strata: Sequence[str]) -> dict[str, list[int]]:
    """Require exactly five fresh, unique integer IDs in each named stratum."""

    if not isinstance(plan, dict) or set(plan) != set(strata):
        raise ProtocolError(f"Seed plan keys must be exactly {list(strata)}")
    validated: dict[str, list[int]] = {}
    seen: set[int] = set()
    for stratum in strata:
        seeds = plan[stratum]
        if not isinstance(seeds, list) or len(seeds) != 5:
            raise ProtocolError(f"{stratum}: exactly five seed IDs are required")
        if len(set(seeds)) != 5:
            raise ProtocolError(f"{stratum}: duplicate seed ID")
        for seed in seeds:
            if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
                raise ProtocolError(f"{stratum}: seed IDs must be nonnegative integers")
            for lower, upper, label in DEVELOPMENT_SEED_RANGES:
                if lower <= seed < upper:
                    raise ProtocolError(f"{stratum}: seed overlaps {label}")
            if seed in seen:
                raise ProtocolError(f"{stratum}: seed is aliased across strata")
            seen.add(seed)
        validated[stratum] = list(seeds)
    return validated


def require_external_path(path: Path, root: Path, *, label: str) -> Path:
    resolved = Path(path).expanduser().resolve(strict=False)
    resolved_root = Path(root).resolve()
    if resolved == resolved_root or resolved_root in resolved.parents:
        raise ProtocolError(f"{label} must be outside the repository: {resolved}")
    return resolved


def ledger_lock_path(path: Path) -> Path:
    """Return the one lock path used by both custody checks and the ledger writer."""
    return path.with_name(path.name + ".lock")


def git_custody(root: Path) -> dict[str, Any]:
    """Return clean HEAD custody; every git/query/parse failure is fatal."""

    commands = {
        "head": ("git", "-C", str(root), "rev-parse", "HEAD"),
        "status": ("git", "-C", str(root), "status", "--porcelain=v1", "--untracked-files=all"),
    }
    outputs: dict[str, str] = {}
    for name, command in commands.items():
        try:
            completed = subprocess.run(
                command,
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=30,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise ProtocolError(f"Git {name} query failed: {exc}") from exc
        if completed.returncode != 0:
            raise ProtocolError(f"Git {name} query failed with exit {completed.returncode}")
        outputs[name] = completed.stdout.strip()
    head = outputs["head"]
    if len(head) != 40 or any(character not in "0123456789abcdef" for character in head):
        raise ProtocolError("Git HEAD is not a full lowercase SHA-1")
    return {"head": head, "clean": not bool(outputs["status"]), "status": outputs["status"]}


def host_environment() -> dict[str, Any]:
    packages: dict[str, str] = {}
    for distribution in ("numpy", "scipy", "ortools"):
        try:
            packages[distribution] = version(distribution)
        except PackageNotFoundError:
            packages[distribution] = "UNAVAILABLE"
    host = {
        "node": platform.node(),
        "system": platform.system(),
        "release": platform.release(),
        "machine": platform.machine(),
    }
    threads = {name: os.environ.get(name) for name in THREAD_VARIABLES}
    return {
        "host": host,
        "host_fingerprint": canonical_sha256(host),
        "python": sys.version,
        "python_executable_identity": canonical_sha256(Path(sys.executable).name),
        "packages": packages,
        "thread_environment": threads,
    }


def source_hashes(root: Path, relative_paths: Iterable[str]) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for relative in relative_paths:
        candidate = Path(relative)
        if candidate.is_absolute() or ".." in candidate.parts:
            raise ProtocolError(f"Unsafe hashed source path: {relative}")
        path = root / candidate
        try:
            hashes[candidate.as_posix()] = file_sha256(path)
        except OSError as exc:
            raise ProtocolError(f"Cannot hash required source {relative}: {exc}") from exc
    return hashes


def validate_native_artifacts(artifacts: Any) -> dict[str, Any]:
    """Require resolved native files and solver-backend provenance, never silent fallbacks."""

    if not isinstance(artifacts, Mapping):
        raise ProtocolError("Native artifact provenance is required")
    validated = dict(artifacts)
    for name in ("reservation_core", "adaptive_traffic_core"):
        artifact = validated.get(name)
        if not isinstance(artifact, Mapping):
            raise ProtocolError(f"Missing native artifact pin: {name}")
        path = artifact.get("path")
        digest = artifact.get("sha256")
        if not isinstance(path, str) or not path:
            raise ProtocolError(f"Native artifact path is required: {name}")
        if (
            not isinstance(digest, str)
            or len(digest) != 64
            or any(character not in "0123456789abcdef" for character in digest)
        ):
            raise ProtocolError(f"Native artifact SHA-256 is invalid: {name}")
    if not isinstance(validated.get("solver_backends"), Mapping):
        raise ProtocolError("Solver backend provenance is required")
    return validated


def manifest_digest(manifest: Mapping[str, Any]) -> str:
    payload = dict(manifest)
    payload.pop("manifest_sha256", None)
    return canonical_sha256(payload)


def _write_exclusive_immutable(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = canonical_bytes(payload) + b"\n"
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o444)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        path.chmod(stat.S_IREAD)
    except FileExistsError as exc:
        raise ProtocolError(f"Preregistration already exists; refusing overwrite: {path}") from exc
    except OSError as exc:
        raise ProtocolError(f"Cannot exclusively create preregistration {path}: {exc}") from exc


def prepare_holdout_manifest(
    *,
    seed_plan_path: Path,
    manifest_path: Path,
    output_path: Path,
    root: Path,
    strata: Sequence[str],
    hashed_sources: Sequence[str],
    protocol: Mapping[str, Any],
    intended_options: Mapping[str, Any],
    native_artifacts: Mapping[str, Any],
    custody: Mapping[str, Any] | None = None,
    environment: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate and write a one-shot manifest, returning without simulation."""

    seed_plan_path = Path(seed_plan_path).resolve(strict=True)
    manifest_path = require_external_path(manifest_path, root, label="Manifest path")
    output_path = require_external_path(output_path, root, label="Output path")
    if manifest_path == output_path:
        raise ProtocolError("Manifest and result output must be different files")
    observed_custody = dict(custody) if custody is not None else git_custody(root)
    if not observed_custody.get("clean"):
        raise ProtocolError("Preregistration requires a clean git working tree")
    plan = validate_seed_plan(read_json_strict(seed_plan_path), strata)
    observed_environment = dict(environment) if environment is not None else host_environment()
    if any(
        observed_environment.get("thread_environment", {}).get(name) != "1"
        for name in THREAD_VARIABLES
    ):
        raise ProtocolError("All preregistered BLAS/thread environment values must be '1'")
    options = dict(intended_options)
    if options.get("workers") != 1 or options.get("mode") != "full":
        raise ProtocolError("Sealed execution is full/single-worker only")
    manifest: dict[str, Any] = {
        "schema_version": MANIFEST_SCHEMA,
        "git_head": observed_custody.get("head"),
        "clean_git_at_prepare": True,
        "seed_plan_sha256": file_sha256(seed_plan_path),
        "seed_plan": plan,
        "seed_order": {stratum: list(plan[stratum]) for stratum in strata},
        "source_sha256": source_hashes(root, hashed_sources),
        "host_environment": observed_environment,
        "native_artifacts": validate_native_artifacts(native_artifacts),
        "protocol": dict(protocol),
        "intended_options": options,
        "output_path": str(output_path),
        "quiet_host_confirmation_required": observed_environment.get("host_fingerprint"),
    }
    if not isinstance(manifest["git_head"], str) or len(manifest["git_head"]) != 40:
        raise ProtocolError("Preregistration requires a full git HEAD")
    manifest["manifest_sha256"] = manifest_digest(manifest)
    _write_exclusive_immutable(manifest_path, manifest)
    return manifest


def verify_holdout_manifest(
    *,
    seed_plan_path: Path,
    manifest_path: Path,
    output_path: Path,
    root: Path,
    strata: Sequence[str],
    hashed_sources: Sequence[str],
    expected_protocol: Mapping[str, Any],
    intended_options: Mapping[str, Any],
    native_artifacts: Mapping[str, Any],
    quiet_host_confirmation: str,
    custody: Mapping[str, Any] | None = None,
    environment: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Authenticate every preregistered execution assumption before any run."""

    manifest_path = require_external_path(manifest_path, root, label="Manifest path")
    output_path = require_external_path(output_path, root, label="Output path")
    manifest = read_json_strict(manifest_path)
    if not isinstance(manifest, dict) or manifest.get("schema_version") != MANIFEST_SCHEMA:
        raise ProtocolError("Unsupported or malformed confirmation manifest")
    if manifest.get("manifest_sha256") != manifest_digest(manifest):
        raise ProtocolError("Manifest digest mismatch (tamper or incomplete write)")
    observed_custody = dict(custody) if custody is not None else git_custody(root)
    if not observed_custody.get("clean") or observed_custody.get("head") != manifest.get(
        "git_head"
    ):
        raise ProtocolError("Execution HEAD/clean-tree state differs from preregistration")
    observed_environment = dict(environment) if environment is not None else host_environment()
    if observed_environment != manifest.get("host_environment"):
        raise ProtocolError(
            "Host/Python/dependency/thread environment differs; no host switching is permitted"
        )
    if not quiet_host_confirmation or quiet_host_confirmation != manifest.get(
        "quiet_host_confirmation_required"
    ):
        raise ProtocolError(
            "Explicit quiet-host confirmation does not match the preregistered host"
        )
    plan_path = Path(seed_plan_path).resolve(strict=True)
    if file_sha256(plan_path) != manifest.get("seed_plan_sha256"):
        raise ProtocolError("Seed-plan source digest mismatch")
    plan = validate_seed_plan(read_json_strict(plan_path), strata)
    if plan != manifest.get("seed_plan") or plan != manifest.get("seed_order"):
        raise ProtocolError("Seed identities/order differ from preregistration")
    if manifest.get("source_sha256") != source_hashes(root, hashed_sources):
        raise ProtocolError("Confirmatory tape/evaluator/config source hash mismatch")
    if manifest.get("native_artifacts") != validate_native_artifacts(native_artifacts):
        raise ProtocolError("Resolved native artifact or solver backend provenance differs")
    if manifest.get("protocol") != dict(expected_protocol):
        raise ProtocolError("Protocol/grid/inference/censor content differs from preregistration")
    if manifest.get("intended_options") != dict(intended_options):
        raise ProtocolError("Execution arguments differ from intended preregistered options")
    if manifest.get("output_path") != str(output_path):
        raise ProtocolError("Execution output differs from the preregistered external path")
    if Path(manifest_path).resolve() in {Path(output_path).resolve(), plan_path}:
        raise ProtocolError("Execution would overwrite preregistration or seed-plan input")
    return manifest


def atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    """Atomically replace a JSON checkpoint in the same external directory."""

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = canonical_bytes(payload) + b"\n"
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except OSError:
            pass
        raise


def atomic_publish_json(path: Path, payload: Mapping[str, Any]) -> None:
    """Atomically link a complete same-directory temporary file without replacement."""

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = canonical_bytes(payload) + b"\n"
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary_name, path)
    except FileExistsError as exc:
        raise ProtocolError(f"Final output already exists; refusing overwrite: {path}") from exc
    except OSError as exc:
        raise ProtocolError(f"Cannot atomically publish final output {path}: {exc}") from exc
    finally:
        try:
            os.unlink(temporary_name)
        except OSError:
            pass


class _SingleWriterLock:
    """Nonblocking OS byte lock; a stale file alone never blocks restart."""

    def __init__(self, path: Path):
        self.path = path
        self.stream: Any = None

    def __enter__(self) -> "_SingleWriterLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.stream = self.path.open("a+b")
        self.stream.seek(0, os.SEEK_END)
        if self.stream.tell() == 0:
            self.stream.write(b"0")
            self.stream.flush()
        self.stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(self.stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            self.stream.close()
            self.stream = None
            raise ProtocolError(
                f"Another writer holds the invocation ledger lock: {self.path}"
            ) from exc
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        if self.stream is None:
            return
        self.stream.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(self.stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(self.stream.fileno(), fcntl.LOCK_UN)
        self.stream.close()
        self.stream = None


class RunLedger:
    """Atomic per-identity ledger with retained failures and explicit resume."""

    def __init__(
        self,
        path: Path,
        *,
        manifest_sha256: str,
        environment: Mapping[str, Any],
        tasks: Sequence[Mapping[str, Any]],
        identity: Callable[[Mapping[str, Any]], str],
    ):
        self.path = Path(path)
        self.manifest_sha256 = manifest_sha256
        self.environment_sha256 = canonical_sha256(environment)
        self.identity = identity
        self.tasks = [dict(task) for task in tasks]
        self.task_ids = [identity(task) for task in self.tasks]
        if len(set(self.task_ids)) != len(self.task_ids):
            raise ProtocolError("Duplicate deterministic run identity in task grid")
        self.task_sha256 = {identity(task): canonical_sha256(task) for task in self.tasks}
        self.expected_order_sha256 = canonical_sha256(self.task_ids)
        self._lock = _SingleWriterLock(ledger_lock_path(self.path))
        self.data: dict[str, Any] = {}
        self._entered = False
        self._resumed = False

    def _new_data(self) -> dict[str, Any]:
        return {
            "schema_version": LEDGER_SCHEMA,
            "manifest_sha256": self.manifest_sha256,
            "host_environment_sha256": self.environment_sha256,
            "expected_order_sha256": self.expected_order_sha256,
            "expected_task_count": len(self.tasks),
            "task_sha256": self.task_sha256,
            "records": {},
            "segments": [],
            "complete": False,
        }

    def _validate(self, data: Any) -> dict[str, Any]:
        if not isinstance(data, dict):
            raise ProtocolError("Ledger root must be an object")
        expected = self._new_data()
        for key in (
            "schema_version",
            "manifest_sha256",
            "host_environment_sha256",
            "expected_order_sha256",
            "expected_task_count",
            "task_sha256",
        ):
            if data.get(key) != expected[key]:
                raise ProtocolError(f"Ledger {key} does not match this manifest/host/task grid")
        records = data.get("records")
        if not isinstance(records, dict) or not set(records) <= set(self.task_ids):
            raise ProtocolError("Ledger contains missing-type or alien task records")
        for task_id, record in records.items():
            if (
                not isinstance(record, dict)
                or record.get("task_sha256") != self.task_sha256[task_id]
            ):
                raise ProtocolError(f"Ledger identity/SHA mismatch for {task_id}")
            if record.get("status") not in {"success", "failure"}:
                raise ProtocolError(f"Ledger record status invalid for {task_id}")
            if not isinstance(record.get("attempts"), list) or not record["attempts"]:
                raise ProtocolError(f"Ledger attempts missing for {task_id}")
        if not isinstance(data.get("segments"), list) or not isinstance(data.get("complete"), bool):
            raise ProtocolError("Ledger segment/completion metadata invalid")
        if data["complete"] and (
            len(records) != len(self.task_ids)
            or any(record["status"] != "success" for record in records.values())
        ):
            raise ProtocolError("Complete ledger must contain every successful task")
        return data

    def __enter__(self) -> "RunLedger":
        self._lock.__enter__()
        try:
            exists = self.path.exists()
            if exists and not self._resumed_requested:
                raise ProtocolError(
                    "Ledger exists; restart requires explicit --resume and never discards partials"
                )
            if self._resumed_requested and not exists:
                raise ProtocolError("Cannot resume a missing ledger")
            self.data = self._validate(read_json_strict(self.path)) if exists else self._new_data()
            if self.data["complete"] and not self._resumed_requested:
                raise ProtocolError("Ledger is already complete; duplicate invocation rejected")
            self._resumed = exists
            self.data["segments"].append(
                {
                    "resumed": exists,
                    "started_unix_s": time.time(),
                    "successes_at_start": self.success_count,
                }
            )
            self._entered = True
            atomic_write_json(self.path, self.data)
            return self
        except Exception:
            self._lock.__exit__(None, None, None)
            raise

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self._entered = False
        self._lock.__exit__(exc_type, exc, traceback)

    @property
    def _resumed_requested(self) -> bool:
        return bool(getattr(self, "resume_requested", False))

    def request_resume(self) -> None:
        self.resume_requested = True

    @property
    def success_count(self) -> int:
        return sum(
            record.get("status") == "success" for record in self.data.get("records", {}).values()
        )

    def pending_tasks(self) -> list[dict[str, Any]]:
        if not self._entered:
            raise ProtocolError("Ledger must be entered before scheduling")
        return [
            dict(task)
            for task in self.tasks
            if self.identity(task) not in self.data["records"]
        ]

    def _record(self, task: Mapping[str, Any], status: str, detail: Mapping[str, Any]) -> None:
        if not self._entered:
            raise ProtocolError("Ledger must be entered before recording")
        task_id = self.identity(task)
        if task_id not in self.task_sha256 or canonical_sha256(task) != self.task_sha256[task_id]:
            raise ProtocolError("Attempt to record an alien or modified task identity")
        previous = self.data["records"].get(task_id)
        if previous is not None and previous["status"] == "success":
            raise ProtocolError(f"Duplicate successful run rejected: {task_id}")
        attempts = list(previous["attempts"]) if previous else []
        attempt_detail = dict(detail)
        attempt_detail.pop("row", None)
        attempts.append({"status": status, "recorded_unix_s": time.time(), **attempt_detail})
        self.data["records"][task_id] = {
            "task_sha256": self.task_sha256[task_id],
            "status": status,
            "attempts": attempts,
            **({"row": dict(detail["row"])} if status == "success" else {}),
        }
        atomic_write_json(self.path, self.data)

    def record_success(self, task: Mapping[str, Any], row: Mapping[str, Any]) -> None:
        canonical_bytes(row)
        self._record(task, "success", {"row": dict(row)})

    def record_failure(self, task: Mapping[str, Any], exc: BaseException) -> None:
        detail = {"exception_type": type(exc).__name__, "exception_message": str(exc)[:2000]}
        self._record(task, "failure", detail)

    def finish(self) -> list[dict[str, Any]]:
        """Return rows only after exact, successful, duplicate-free identity validation."""

        if not self._entered:
            raise ProtocolError("Ledger must be entered before completion")
        records = self.data["records"]
        if set(records) != set(self.task_ids):
            raise ProtocolError("Summary forbidden: confirmation identity set is incomplete")
        failed = [task_id for task_id in self.task_ids if records[task_id]["status"] != "success"]
        if failed:
            raise ProtocolError(
                f"Summary forbidden: {len(failed)} confirmation identities have failures"
            )
        rows = [records[task_id]["row"] for task_id in self.task_ids]
        was_complete = self.data["complete"]
        if not was_complete:
            self.data["complete"] = True
            self.data["completed_unix_s"] = time.time()
        self.data["segments"][-1]["successes_at_end"] = self.success_count
        self.data["segments"][-1]["finalization_resume"] = was_complete
        atomic_write_json(self.path, self.data)
        return rows
