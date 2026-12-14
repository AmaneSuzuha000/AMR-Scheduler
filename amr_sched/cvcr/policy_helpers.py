"""Self-contained CVCR policy resolution, summary, and pure-NumPy helpers.

Replaces legacy RL/baselines policy-registry hooks so physical ROS 2 / Nav2
bridges and CVCR controllers operate with zero PyTorch or research-baseline
dependencies.
"""

from __future__ import annotations

import hashlib
import math
from pathlib import Path
from typing import Any, Optional

import numpy as np

_SHA256_CACHE: dict[str, str] = {}
_WEIGHTS_CACHE: dict[str, dict[str, np.ndarray]] = {}

SUPPORTED_CVCR_POLICIES: tuple[str, ...] = (
    "V13_KITTING_DET",
    "V15_EA_JOINT",
    "V16_EA_JOINT",
    "V17_EA_JOINT",
    "V18_EA_JOINT",
    "V20_NAJS",
    "V20_1_NAJS",
)

_POLICY_ALIASES: dict[str, str] = {
    "v13": "V13_KITTING_DET",
    "v13_kitting_det": "V13_KITTING_DET",
    "v15": "V15_EA_JOINT",
    "v15_ea_joint": "V15_EA_JOINT",
    "v16": "V16_EA_JOINT",
    "v16_ea_joint": "V16_EA_JOINT",
    "v17": "V17_EA_JOINT",
    "v17_ea_joint": "V17_EA_JOINT",
    "v18": "V18_EA_JOINT",
    "v18_ea_joint": "V18_EA_JOINT",
    "v20": "V20_NAJS",
    "v20_najs": "V20_NAJS",
    "v20_1_najs": "V20_1_NAJS",
}


def is_registered_policy(name: str) -> bool:
    """Return True if ``name`` matches a built-in CVCR policy or alias."""
    raw = str(name or "").strip()
    return raw in SUPPORTED_CVCR_POLICIES or raw.lower() in _POLICY_ALIASES


def is_external_policy(name: str) -> bool:
    """Return False because v3.0 core ships only self-contained CVCR policies."""
    _ = name
    return False


def resolve_policy_name(name: str) -> str:
    """Resolve user/CLI policy identifier or alias into its canonical name."""
    raw = str(name or "").strip()
    if not raw:
        raise ValueError("Policy name must be non-empty.")
    if raw in SUPPORTED_CVCR_POLICIES:
        return raw
    canon = _POLICY_ALIASES.get(raw.lower())
    if canon is not None:
        return canon
    return raw


def build_external_proposer(
    name: str,
    *,
    seed: int = 0,
    use_rust: bool = False,
) -> Optional[Any]:
    """Return None for internal policies; external research baselines are archived."""
    _ = (name, seed, use_rust)
    return None


def load_internal_cvcr_policy(
    name: str,
    *,
    max_rust_verifications: int = 4,
    candidate_mode: str = "full",
    hysteresis_mode: str = "default",
    allow_missing_pgmpo: bool = False,
    allow_v17_fallback: bool = False,
) -> Optional[Any]:
    """Load a coordinator-local V16, V17, or V18 policy from its required checkpoints."""
    canon = resolve_policy_name(name)
    if canon == "V16_EA_JOINT":
        from amr_sched.cvcr.v16_frontier import DEFAULT_V16_CKPT, V16FrontierPolicy

        if not DEFAULT_V16_CKPT.is_file():
            raise FileNotFoundError(f"Required V16 checkpoint not found: {DEFAULT_V16_CKPT}")
        pol = V16FrontierPolicy.from_npz(DEFAULT_V16_CKPT)
        pol._checkpoint_sha256 = file_sha256(DEFAULT_V16_CKPT)
        return pol
    if canon == "V17_EA_JOINT":
        from amr_sched.cvcr.v17_window_protection import DEFAULT_V17_CKPT, load_v17_window_policy

        pol = load_v17_window_policy(
            DEFAULT_V17_CKPT,
            router_mode="learned",
            ranker_mode="pairwise",
            enable_restraint=True,
            allow_fallback=allow_v17_fallback,
        )
        pol._checkpoint_sha256 = file_sha256(DEFAULT_V17_CKPT) if DEFAULT_V17_CKPT.is_file() else None
        return pol
    if canon == "V18_EA_JOINT":
        from amr_sched.cvcr.v17_window_protection import DEFAULT_V17_CKPT
        from amr_sched.cvcr.v18_frontier_synthesis import load_v18_synthesis_policy

        pol = load_v18_synthesis_policy(
            path=DEFAULT_V17_CKPT,
            max_rust_verifications=max_rust_verifications,
            candidate_mode=candidate_mode,
            hysteresis_mode=hysteresis_mode,
            allow_missing_pgmpo=allow_missing_pgmpo,
            allow_v17_fallback=allow_v17_fallback,
        )
        if not pol.pgmpo.ready and not allow_missing_pgmpo:
            raise RuntimeError("V18_EA_JOINT requires the trained PGMPO checkpoint")
        v17_sha = pol.v17_checkpoint_sha256 or "none"
        pg_sha = pol.pgmpo.checkpoint_sha256 or "none"
        pol._checkpoint_sha256 = f"v17:{v17_sha[:16]}+pgmpo:{pg_sha[:16]}"
        return pol
    return None


def _percentile(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    pos = max(0.0, min(1.0, float(q))) * (len(sorted_vals) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(sorted_vals[lo])
    frac = pos - lo
    return float(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac)


def summarize_physical_run(
    coord: Any,
    ops: list[Any],
    *,
    budget_ms: Optional[float] = None,
) -> dict[str, Any]:
    """Summarize causal coordination latency, churn, makespan, and tardiness."""
    triggered = [h for h in getattr(coord, "history", ()) if h.triggered]
    propose_ms = sorted(float(h.propose_ms) for h in triggered)
    e2e_ms = sorted(
        float(getattr(h, "e2e_ms", 0.0))
        for h in triggered
        if float(getattr(h, "e2e_ms", 0.0)) > 0.0
    )
    eff_budget = float(
        budget_ms if budget_ms is not None else getattr(coord, "budget_ms", 20.0)
    )
    overruns = sum(1 for v in propose_ms if v > eff_budget)
    eval_objs = [
        float(h.eval_objective) for h in triggered if h.eval_objective is not None
    ]
    tasks = list(getattr(coord.simulator, "tasks", ()))
    task_tard = sum(
        max(0.0, float(t.complete_step) - float(t.due_step))
        for t in tasks
        if t.complete_step is not None and t.due_step is not None
    )
    op_tard = sum(
        max(0.0, float(o.end_step) - float(o.due_step))
        for o in ops
        if o.end_step is not None and o.due_step is not None
    )
    makespan_steps = max(
        (int(o.end_step) for o in ops if o.end_step is not None),
        default=int(getattr(coord.simulator, "_step_cursor", 0)),
    )
    return {
        "policy": str(getattr(coord, "policy_method", "")),
        "requested_policy": str(
            getattr(coord, "requested_policy_method", getattr(coord, "policy_method", ""))
        ),
        "triggered_count": len(triggered),
        "accepted_count": sum(1 for h in triggered if h.receipt_accepted),
        "propose_ms_mean": round(sum(propose_ms) / len(propose_ms), 3) if propose_ms else 0.0,
        "propose_ms_p95": round(_percentile(propose_ms, 0.95), 3) if propose_ms else 0.0,
        "propose_ms_p99": round(_percentile(propose_ms, 0.99), 3) if propose_ms else 0.0,
        "propose_ms_max": round(propose_ms[-1], 3) if propose_ms else 0.0,
        "deadline_overrun_rate": round(overruns / len(propose_ms), 6) if propose_ms else 0.0,
        "e2e_feedback_to_commit_ms": {
            "count": len(e2e_ms),
            "mean": round(sum(e2e_ms) / len(e2e_ms), 3) if e2e_ms else 0.0,
            "p95": round(_percentile(e2e_ms, 0.95), 3) if e2e_ms else 0.0,
            "p99": round(_percentile(e2e_ms, 0.99), 3) if e2e_ms else 0.0,
            "max": round(e2e_ms[-1], 3) if e2e_ms else 0.0,
        },
        "eval_objective_mean": round(sum(eval_objs) / len(eval_objs), 4) if eval_objs else None,
        "eval_objective_last": round(eval_objs[-1], 4) if eval_objs else None,
        "makespan_steps": int(makespan_steps),
        "task_tardiness": round(float(task_tard), 4),
        "op_tardiness": round(float(op_tard), 4),
        "reassigned_events": sum(len(h.reassigned_tasks) for h in triggered),
        "detour_events": sum(len(h.replanned_detours) for h in getattr(coord, "history", ())),
    }


def is_in_secondary_hold(sim: Any) -> bool:
    """Return True when faulted assigned tasks exist and are still in hold window."""
    if sim is None:
        return False
    tick = int(getattr(sim, "_step_cursor", 0))
    faulted_set = set(getattr(sim, "_faulted_agvs", set()))
    if not faulted_set:
        return False
    has_held = False
    for t in sim.tasks:
        st = getattr(t, "status", "")
        st_v = getattr(st, "value", str(st)).lower()
        if st_v == "assigned" and t.assigned_agv in faulted_set:
            if tick >= getattr(t, "secondary_window_open_step", 0):
                return False
            has_held = True
    return has_held


def file_sha256(path: Path) -> str:
    """Return cached hex SHA-256 digest for an existing file."""
    p = Path(path).resolve()
    key = f"{p}:{p.stat().st_mtime_ns}:{p.stat().st_size}"
    if key not in _SHA256_CACHE:
        _SHA256_CACHE[key] = hashlib.sha256(p.read_bytes()).hexdigest()
    return _SHA256_CACHE[key]


def elu(x: np.ndarray) -> np.ndarray:
    """Pure-NumPy ELU activation."""
    return np.where(x > 0.0, x, np.expm1(np.clip(x, -20.0, 0.0))).astype(np.float32, copy=False)


def softmax(x: np.ndarray, axis: int = -1) -> np.ndarray:
    """Numerically stable softmax along ``axis``."""
    shifted = x - np.max(x, axis=axis, keepdims=True)
    ex = np.exp(shifted)
    return (ex / np.maximum(1e-12, np.sum(ex, axis=axis, keepdims=True))).astype(np.float32, copy=False)


def layer_norm(x: np.ndarray, w: np.ndarray, b: np.ndarray, eps: float = 1e-5) -> np.ndarray:
    """Pure-NumPy LayerNorm over the trailing feature dimension."""
    mu = x.mean(axis=-1, keepdims=True)
    var = ((x - mu) ** 2).mean(axis=-1, keepdims=True)
    return (((x - mu) / np.sqrt(var + eps)) * w + b).astype(np.float32, copy=False)


def mha_batch(
    q_in: np.ndarray,
    kv_in: np.ndarray,
    in_proj_w: np.ndarray,
    in_proj_b: np.ndarray,
    out_proj_w: np.ndarray,
    out_proj_b: np.ndarray,
    n_heads: int = 4,
) -> np.ndarray:
    """Pure-NumPy batched Multi-Head Attention."""
    B, Lq, D = q_in.shape
    Lk = kv_in.shape[1]
    dh = D // n_heads
    wq, wk, wv = in_proj_w[:D], in_proj_w[D : 2 * D], in_proj_w[2 * D :]
    bq, bk, bv = in_proj_b[:D], in_proj_b[D : 2 * D], in_proj_b[2 * D :]

    q = (q_in @ wq.T + bq).reshape(B, Lq, n_heads, dh).transpose(0, 2, 1, 3)
    k = (kv_in @ wk.T + bk).reshape(B, Lk, n_heads, dh).transpose(0, 2, 1, 3)
    v = (kv_in @ wv.T + bv).reshape(B, Lk, n_heads, dh).transpose(0, 2, 1, 3)

    scores = np.matmul(q, k.transpose(0, 1, 3, 2)) / math.sqrt(float(dh))
    att = softmax(scores, axis=-1)
    out = np.matmul(att, v).transpose(0, 2, 1, 3).reshape(B, Lq, D)
    return (out @ out_proj_w.T + out_proj_b).astype(np.float32, copy=False)


def load_numpy_state_dict(
    ckpt_path: Path,
    *,
    prefer_npz: bool = True,
) -> tuple[dict[str, np.ndarray], Path, str]:
    """Load an ``.npz`` state dict into float32 NumPy arrays."""
    p = Path(ckpt_path)
    npz_sib = p.with_suffix(".npz")
    if p.suffix.lower() == ".npz":
        load_p = p
    elif prefer_npz and npz_sib.is_file():
        load_p = npz_sib
    else:
        load_p = p

    if not load_p.is_file():
        raise FileNotFoundError(f"Checkpoint file not found: {ckpt_path}")

    resolved = load_p.resolve()
    sha = file_sha256(resolved)
    cache_key = f"{resolved}:{sha}"
    if cache_key in _WEIGHTS_CACHE:
        return _WEIGHTS_CACHE[cache_key], resolved, sha

    if resolved.suffix.lower() != ".npz":
        raise ValueError(f"Unsupported non-npz checkpoint in slim v3.0 runtime: {resolved}")
    data = np.load(str(resolved), allow_pickle=False)
    out = {k: np.asarray(data[k], dtype=np.float32) for k in data.files}
    _WEIGHTS_CACHE[cache_key] = out
    return out, resolved, sha
