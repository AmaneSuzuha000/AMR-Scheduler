"""Opt-in, process-isolated access to explicitly exported Stage J legacy assets.

Importing this module does not import historical packages, model frameworks, or
serialization formats.  A worker is contacted only through one JSON request on
stdin and one JSON response on stdout.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Mapping

REQUEST_SCHEMA = "stage-j.legacy-request.v1"
RESULT_SCHEMA = "stage-j.legacy-result.v1"
MANIFEST_SCHEMA = "stage-j.asset-manifest.v1"
_HEX_40 = re.compile(r"[0-9a-f]{40}\Z")
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")


class ProtocolError(RuntimeError):
    """A worker response or local protocol value is invalid."""


class AssetVerificationError(RuntimeError):
    """Exported bytes do not match the pinned asset manifest."""


class DependencyUnavailable(RuntimeError):
    """An explicitly configured optional dependency is absent."""


@dataclass(frozen=True)
class LegacyRequest:
    """A small JSON-serializable request; historical Python objects are not accepted."""

    operation: str
    payload: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.operation, str) or not self.operation.strip():
            raise ValueError("operation must be a non-empty string")
        if not isinstance(self.payload, Mapping):
            raise TypeError("payload must be a mapping")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": REQUEST_SCHEMA,
            "operation": self.operation,
            "payload": dict(self.payload),
            "actuation_enabled": False,
        }


@dataclass(frozen=True)
class LegacyResult:
    """Validated worker status with structured payloads and errors."""

    status: str
    payload: Mapping[str, Any] | None = None
    error: Mapping[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.status not in {"OK", "UNAVAILABLE", "ERROR"}:
            raise ValueError("status must be OK, UNAVAILABLE, or ERROR")
        if self.payload is not None and not isinstance(self.payload, Mapping):
            raise TypeError("result payload must be a mapping or null")
        if self.error is not None and not isinstance(self.error, Mapping):
            raise TypeError("result error must be a mapping or null")

    @classmethod
    def from_dict(cls, value: Any) -> "LegacyResult":
        if not isinstance(value, dict) or value.get("schema_version") != RESULT_SCHEMA:
            raise ProtocolError(f"worker response schema must be {RESULT_SCHEMA}")
        if set(value) != {"schema_version", "status", "payload", "error"}:
            raise ProtocolError("worker response has missing or unknown fields")
        try:
            result = cls(value["status"], value["payload"], value["error"])
        except (TypeError, ValueError) as exc:
            raise ProtocolError(str(exc)) from exc
        if result.status == "OK" and result.error is not None:
            raise ProtocolError("an OK response cannot contain an error")
        if result.status != "OK" and result.error is None:
            raise ProtocolError("UNAVAILABLE and ERROR responses require a structured error")
        # Reject non-JSON values and NaN/Infinity nested anywhere in the response.
        json.dumps(value, allow_nan=False)
        return result

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": RESULT_SCHEMA,
            "status": self.status,
            "payload": dict(self.payload) if self.payload is not None else None,
            "error": dict(self.error) if self.error is not None else None,
        }


def _error_result(error_type: str, message: str, **details: Any) -> LegacyResult:
    return LegacyResult(
        "ERROR",
        None,
        {"type": error_type, "message": message, "details": details},
    )


def _unavailable(message: str, **details: Any) -> LegacyResult:
    return LegacyResult(
        "UNAVAILABLE",
        None,
        {"type": "dependency_unavailable", "message": message, "details": details},
    )


def _safe_relative_path(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise AssetVerificationError("manifest path must be a non-empty string")
    if "\\" in value or ":" in value or PurePosixPath(value).is_absolute():
        raise AssetVerificationError(f"unsafe manifest path: {value!r}")
    parts = value.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise AssetVerificationError(f"unsafe manifest path: {value!r}")
    if any(part.endswith((" ", ".")) for part in parts):
        raise AssetVerificationError(f"unsafe manifest path: {value!r}")
    if any(part.split(".", 1)[0].upper() in {
        "CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    } for part in parts):
        raise AssetVerificationError(f"reserved manifest path: {value!r}")
    return value


def _contained(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


class LegacyAdapter:
    """Run an explicit legacy worker without altering this Python process.

    This is process isolation for reproducibility and dependency separation, not
    a security boundary for executing untrusted code.
    """

    def __init__(
        self,
        *,
        asset_root: Path | str | None = None,
        manifest_path: Path | str | None = None,
        worker_entry: Path | str | None = None,
        python_executable: Path | str | None = None,
        timeout_s: float = 30.0,
        max_output_bytes: int = 1_048_576,
    ) -> None:
        if not isinstance(timeout_s, (int, float)) or isinstance(timeout_s, bool) or timeout_s <= 0:
            raise ValueError("timeout_s must be positive")
        if (
            not isinstance(max_output_bytes, int)
            or isinstance(max_output_bytes, bool)
            or max_output_bytes <= 0
        ):
            raise ValueError("max_output_bytes must be a positive integer")
        self.asset_root = Path(asset_root).resolve() if asset_root is not None else None
        self.manifest_path = Path(manifest_path).resolve() if manifest_path is not None else None
        self.worker_entry = Path(worker_entry).resolve() if worker_entry is not None else None
        self.python_executable = os.fspath(python_executable or sys.executable)
        self.timeout_s = float(timeout_s)
        self.max_output_bytes = max_output_bytes
        repository = Path(__file__).resolve().parents[2]
        if self.asset_root is not None and _contained(self.asset_root, repository):
            raise ValueError("asset_root must be outside the repository")
        if self.worker_entry is not None and self.asset_root is not None:
            if not _contained(self.worker_entry, self.asset_root):
                raise ValueError("worker_entry must be inside asset_root")

    def _configuration_error(self) -> LegacyResult | None:
        missing = [
            name
            for name, value in (
                ("asset_root", self.asset_root),
                ("manifest_path", self.manifest_path),
                ("worker_entry", self.worker_entry),
            )
            if value is None
        ]
        if missing:
            return _unavailable("adapter is not fully configured", missing=missing)
        if not self.python_executable or not Path(self.python_executable).exists():
            return _unavailable(
                "configured Python executable is unavailable", executable=self.python_executable
            )
        if not self.asset_root.is_dir():
            return _unavailable("external asset root is unavailable")
        if not self.manifest_path.is_file():
            return _unavailable("asset manifest is unavailable")
        if not self.worker_entry.is_file():
            return _unavailable("explicit worker entry is unavailable")
        return None

    def _verify_assets(self) -> None:
        try:
            manifest = json.loads(
                self.manifest_path.read_text(encoding="utf-8"),
                parse_constant=lambda value: (_ for _ in ()).throw(
                    AssetVerificationError(f"non-finite manifest value: {value}")
                ),
            )
        except AssetVerificationError:
            raise
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise AssetVerificationError(f"cannot parse asset manifest: {exc}") from exc
        if not isinstance(manifest, dict) or manifest.get("schema_version") != MANIFEST_SCHEMA:
            raise AssetVerificationError("unexpected asset manifest schema")
        if not _HEX_40.fullmatch(str(manifest.get("source_commit", ""))):
            raise AssetVerificationError("manifest has no full source commit")
        assets = manifest.get("assets")
        if not isinstance(assets, list) or not assets:
            raise AssetVerificationError("manifest assets must be a non-empty list")
        seen: set[str] = set()
        for asset in assets:
            if not isinstance(asset, dict):
                raise AssetVerificationError("manifest asset must be an object")
            relative = _safe_relative_path(asset.get("path"))
            folded = relative.casefold()
            if folded in seen:
                raise AssetVerificationError(f"duplicate or case-colliding asset: {relative}")
            seen.add(folded)
            size = asset.get("size_bytes")
            if isinstance(size, bool) or not isinstance(size, int) or size < 0:
                raise AssetVerificationError(f"invalid asset length: {relative}")
            if not _SHA256.fullmatch(str(asset.get("sha256", ""))):
                raise AssetVerificationError(f"invalid asset SHA256: {relative}")
            path = self.asset_root.joinpath(*relative.split("/"))
            if not _contained(path.resolve(strict=False), self.asset_root):
                raise AssetVerificationError(f"asset escapes external root: {relative}")
            if not path.is_file():
                raise DependencyUnavailable(f"exported asset is unavailable: {relative}")
            data = path.read_bytes()
            if len(data) != size or hashlib.sha256(data).hexdigest() != asset["sha256"]:
                raise AssetVerificationError(f"asset length or SHA256 mismatch: {relative}")

    def run(self, request: LegacyRequest) -> LegacyResult:
        """Verify assets, execute one isolated worker, and validate its response."""

        if not isinstance(request, LegacyRequest):
            raise TypeError("request must be a LegacyRequest")
        configuration_error = self._configuration_error()
        if configuration_error is not None:
            return configuration_error
        try:
            self._verify_assets()
        except DependencyUnavailable as exc:
            return _unavailable(str(exc))
        except (AssetVerificationError, OSError) as exc:
            return _error_result("asset_verification_failed", str(exc))

        envelope = request.to_dict()
        envelope["asset_root"] = os.fspath(self.asset_root)
        envelope["manifest_path"] = os.fspath(self.manifest_path)
        try:
            request_bytes = json.dumps(
                envelope, ensure_ascii=False, sort_keys=True, allow_nan=False
            ).encode("utf-8")
        except (TypeError, ValueError) as exc:
            return _error_result("invalid_request", str(exc))
        environment = os.environ.copy()
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["AMR_ACTUATION_ENABLED"] = "0"
        try:
            completed = subprocess.run(
                [self.python_executable, "-I", "-B", os.fspath(self.worker_entry)],
                input=request_bytes,
                capture_output=True,
                check=False,
                timeout=self.timeout_s,
                cwd=os.fspath(self.asset_root),
                env=environment,
            )
        except subprocess.TimeoutExpired:
            return _error_result(
                "worker_timeout", f"worker exceeded {self.timeout_s} seconds", timeout_s=self.timeout_s
            )
        except OSError as exc:
            return _unavailable(f"could not start worker Python: {exc}")
        if completed.returncode != 0:
            return _error_result(
                "worker_exit",
                f"worker exited with code {completed.returncode}",
                exit_code=completed.returncode,
                stderr=completed.stderr.decode("utf-8", "replace")[-4000:],
            )
        if len(completed.stdout) > self.max_output_bytes:
            return _error_result(
                "output_limit",
                f"worker stdout exceeded {self.max_output_bytes} bytes",
                size_bytes=len(completed.stdout),
            )
        try:
            text = completed.stdout.decode("utf-8")
            value = json.loads(
                text,
                parse_constant=lambda constant: (_ for _ in ()).throw(
                    ProtocolError(f"non-finite worker number: {constant}")
                ),
            )
            return LegacyResult.from_dict(value)
        except (UnicodeError, json.JSONDecodeError, ProtocolError, ValueError) as exc:
            return _error_result("invalid_worker_response", str(exc))

    def execute(self, request: LegacyRequest) -> LegacyResult:
        """Alias for callers that prefer an explicit execution verb."""

        return self.run(request)

    def probe(self) -> LegacyResult:
        """Ask the worker for availability without importing anything locally."""

        return self.run(LegacyRequest("probe", {}))
