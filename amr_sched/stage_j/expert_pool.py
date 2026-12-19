"""Stage J+ dual-channel registry and isolated historical-expert launcher.

The industrial registry is deliberately conservative: a historical candidate
proposer is not an industrial dispatcher until a real causal/prefix adapter is
implemented.  Historical execution is always delegated to an isolated child.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from amr_sched.stage_j.legacy_adapter import LegacyAdapter, LegacyRequest

PINNED_COMMIT = "f1fc1660c863112f4913a009cf218807db59ff0e"
DEFAULT_ASSET_ROOT = Path("E:/Remote/AMR_stage_j_evidence/wave1/J1-C/assets")
DEFAULT_MANIFEST = DEFAULT_ASSET_ROOT.parent / "asset_manifest.json"
WAVE1_ASSET_ROOT = DEFAULT_ASSET_ROOT.resolve(strict=False)
FROZEN_EXPERT_ORDER = (
    "V18_EA_JOINT", "V19_ADAPTIVE_RL", "V19_HETERO_RL", "V19_STAGED_RL",
    "V20_NAJS", "V20_1_NAJS", "IJCAI26_PGMPO", "ASC26_MA_TRANS",
    "FGCS26_REN_GNN", "rule_v10",
)
LEGACY_GAPS = (
    "NATIVE_VS_CAUSAL_SNAPSHOT_SCHEMA_GAP",
    "CANDIDATE_PROPOSAL_VS_PREFIX_ACTION_GAP",
    "NATIVE_TX_OWNER_REJECTS_UNIFIED_WRITER:amr_sched/cvcr/transaction.py:46-68",
    "NO_SYNTHETIC_FEATURE_PADDING",
)


@dataclass(frozen=True, slots=True)
class ExpertSpec:
    id: str
    channel: str
    source_commit: str
    input_schema: str
    output_schema: str
    owner: str
    backend: str
    required_assets: tuple[tuple[str, str], ...]
    status: str
    gap_codes: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.channel not in {"industrial", "historical_isolated"}:
            raise ValueError(f"unknown expert channel: {self.channel}")
        if self.status not in {"RUNNABLE_INDUSTRIAL", "ADAPTATION_PENDING", "ISOLATED_BENCHMARK"}:
            raise ValueError(f"unknown expert status: {self.status}")
        if not re.fullmatch(r"[0-9a-f]{40}", self.source_commit):
            raise ValueError("source_commit must be a full hexadecimal commit")


def _spec(identifier: str, status: str, *, backend: str = "numpy", gaps: tuple[str, ...] = ()) -> ExpertSpec:
    historical = status != "RUNNABLE_INDUSTRIAL"
    return ExpertSpec(
        identifier, "historical_isolated" if historical else "industrial",
        PINNED_COMMIT if historical else "14bf503d5bde69c7f0fc51a14717d7831b686f6e",
        "stage-j.native-causal-scenario.v3" if historical else "unified.physical-snapshot.v1",
        "legacy.candidate-proposal.v1" if historical else "unified.guarded-prefix-action.v1",
        "Stage J isolated LegacyAdapter" if historical else "PhysicalPolicyBridge",
        backend, (("source", "amr_sched/baselines/policy_registry.py"),) if historical else (),
        status, gaps,
    )


EXPERT_REGISTRY: tuple[ExpertSpec, ...] = (
    _spec("strong_decoupled", "RUNNABLE_INDUSTRIAL"),
    _spec("h7_m0_bnb", "RUNNABLE_INDUSTRIAL"),
    _spec("uok_rh", "RUNNABLE_INDUSTRIAL", backend="guarded_engine_apply"),
    *(_spec(name, "ISOLATED_BENCHMARK", backend="algorithmic" if name == "rule_v10" else "numpy") for name in FROZEN_EXPERT_ORDER),
)
INDUSTRIAL_REGISTRY: tuple[ExpertSpec, ...] = (
    *(row for row in EXPERT_REGISTRY if row.status == "RUNNABLE_INDUSTRIAL"),
    *(_spec(name, "ADAPTATION_PENDING", gaps=LEGACY_GAPS) for name in FROZEN_EXPERT_ORDER),
    _spec("JointRepair", "ADAPTATION_PENDING", gaps=(
        "OPTIONAL_FAULT_RESPONSE_NOT_INDEPENDENT_DISPATCHER", "COMMITMENT_MUTATION_REQUIRES_JOINT_POLICY",
        "NATIVE_TX_OWNER_REJECTS_UNIFIED_WRITER:amr_sched/cvcr/transaction.py:46-68",
    )),
    _spec("online_crc_lns", "ADAPTATION_PENDING", gaps=(
        "NO_PHYSICAL_POLICY_INGRESS", "CANDIDATE_PROPOSAL_VS_PREFIX_ACTION_GAP",
    )),
)


@dataclass(frozen=True, slots=True)
class IsolatedLauncher:
    adapter: LegacyAdapter
    request_payload: dict[str, Any]

    def __post_init__(self) -> None:
        # Historical imports may emit localized warnings; the structured
        # protocol itself remains canonical UTF-8 JSON.
        object.__setattr__(self.adapter, "_stage_j_utf8", True)

    def run(self, operation: str, payload: dict[str, Any] | None = None) -> Any:
        request = dict(self.request_payload)
        request.update(payload or {})
        previous_utf8 = os.environ.get("PYTHONUTF8")
        previous_io = os.environ.get("PYTHONIOENCODING")
        os.environ["PYTHONUTF8"] = "1"
        os.environ["PYTHONIOENCODING"] = "utf-8"
        try:
            return self.adapter.run(LegacyRequest(operation, request))
        finally:
            if previous_utf8 is None:
                os.environ.pop("PYTHONUTF8", None)
            else:
                os.environ["PYTHONUTF8"] = previous_utf8
            if previous_io is None:
                os.environ.pop("PYTHONIOENCODING", None)
            else:
                os.environ["PYTHONIOENCODING"] = previous_io


def ensure_external_out_dir(path: Path | str, repo_root: Path | str) -> Path:
    destination = Path(path).expanduser().resolve(strict=False)
    root = Path(repo_root).resolve(strict=True)
    if destination == root or root in destination.parents:
        raise ValueError("output directory must resolve outside repository")
    if destination.exists() and not destination.is_dir():
        raise ValueError("output destination is not a directory")
    return destination


def atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=path.parent, delete=False) as stream:
            temporary = stream.name
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and os.path.exists(temporary):
            os.unlink(temporary)


def _contained(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def repo_head(repo_root: Path) -> str:
    completed = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo_root, check=True,
        stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
    )
    commit = completed.stdout.strip()
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise RuntimeError("git returned an invalid HEAD")
    return commit


def verify_original_assets(asset_root: Path | str, manifest_path: Path | str) -> str:
    """Verify the unmodified export using Wave 1's own strict verifier."""
    root = Path(asset_root).resolve(strict=True)
    manifest = Path(manifest_path).resolve(strict=True)
    LegacyAdapter(asset_root=root, manifest_path=manifest, worker_entry=None)._verify_assets()
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if data.get("source_commit") != PINNED_COMMIT:
        raise ValueError("historical export source_commit does not match the pinned commit")
    return hashlib.sha256(manifest.read_bytes()).hexdigest()


def stage_isolated_launcher(
    launcher_dir: Path | str,
    worker_source_path: Path | str,
    repo_commit: str,
    *,
    original_asset_root: Path | str = DEFAULT_ASSET_ROOT,
    original_manifest_path: Path | str = DEFAULT_MANIFEST,
    live_repo_root: Path | str | None = None,
    timeout_s: float = 30.0,
    max_output_bytes: int = 64 * 1024 * 1024,
) -> IsolatedLauncher:
    """Stage only our worker, then invoke the unchanged Wave 1 adapter."""
    if not re.fullmatch(r"[0-9a-f]{40}", repo_commit):
        raise ValueError("repo_commit must contain exactly 40 lowercase hexadecimal characters")
    live_root = Path(live_repo_root or Path(__file__).resolve().parents[2]).resolve(strict=True)
    directory = ensure_external_out_dir(launcher_dir, live_root)
    if directory == WAVE1_ASSET_ROOT or WAVE1_ASSET_ROOT in directory.parents or directory in WAVE1_ASSET_ROOT.parents:
        raise ValueError("launcher directory must not overlap Wave 1 assets")
    original_manifest_sha = verify_original_assets(original_asset_root, original_manifest_path)
    source = Path(worker_source_path).resolve(strict=True)
    if source != live_root / "tools" / "stage_j" / "legacy_worker.py":
        raise ValueError("worker_source_path must be the current Stage J legacy_worker.py")
    worker_bytes = source.read_bytes()
    directory.mkdir(parents=True, exist_ok=True)
    staged = directory / "legacy_worker.py"
    # Explicit replacement is intentional: staging always publishes the live worker bytes.
    staged.write_bytes(worker_bytes)
    if staged.read_bytes() != worker_bytes:
        raise RuntimeError("staged worker is not byte-identical")
    manifest = directory / "launcher_manifest.json"
    atomic_write_json(manifest, {
        "schema_version": "stage-j.asset-manifest.v1", "source_commit": repo_commit,
        "assets": [{"path": "legacy_worker.py", "size_bytes": len(worker_bytes),
                    "sha256": hashlib.sha256(worker_bytes).hexdigest()}],
        "actuation_enabled": False, "field_acceptance": False, "no_T2_claim": True,
    })
    root = Path(original_asset_root).resolve(strict=True)
    original_manifest = Path(original_manifest_path).resolve(strict=True)
    adapter = LegacyAdapter(
        asset_root=directory, manifest_path=manifest, worker_entry=staged,
        timeout_s=timeout_s, max_output_bytes=max_output_bytes,
    )
    payload = {
        "original_asset_root": os.fspath(root),
        "original_manifest_path": os.fspath(original_manifest),
        "original_manifest_sha256": original_manifest_sha,
        "expected_source_commit": PINNED_COMMIT,
        "live_repo_root": os.fspath(live_root),
    }
    return IsolatedLauncher(adapter, payload)


__all__ = [
    "DEFAULT_ASSET_ROOT", "DEFAULT_MANIFEST", "EXPERT_REGISTRY", "FROZEN_EXPERT_ORDER",
    "INDUSTRIAL_REGISTRY", "IsolatedLauncher", "ExpertSpec", "LEGACY_GAPS", "PINNED_COMMIT",
    "repo_head", "stage_isolated_launcher", "verify_original_assets", "atomic_write_json", "ensure_external_out_dir",
]
