"""Isolated Stage J legacy worker: strict JSON on stdout, diagnostics on stderr.

This file is copied byte-for-byte to an external launcher by ``expert_pool``.
It never modifies exported or live assets.  All legacy imports are scoped to
this ``python -I -B`` process and their origin is checked before execution.
"""
from __future__ import annotations

import ast
import builtins
import copy
import ctypes
import hashlib
import importlib
import importlib.util
import json
import math
import os
import platform
import sys
import time
import traceback
from collections import Counter
from contextlib import contextmanager
from dataclasses import asdict, is_dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Iterator

for _name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ[_name] = "1"
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
os.environ["AMR_ACTUATION_ENABLED"] = "0"

ROOT: Path
MANIFEST: dict[str, Any]
MANIFEST_ASSETS: dict[str, dict[str, Any]]
CHECKPOINTS: list[dict[str, Any]] = []
_POLICY_CHECKPOINTS: dict[str, dict[tuple[str, str, str], dict[str, Any]]] = {}
MODULE_ORIGINS: dict[str, dict[str, Any]] = {}
_CONTROL_STATS: Counter[str] = Counter()
_ORIGINAL_NP_LOAD: Any = None
_ORIGINAL_OPEN = builtins.open
SCENARIO_VERSION = "v3"
COST_FIELDS = (
    "cmax", "task_tardiness_cost", "op_tardiness_cost", "unfinished_task_penalty",
    "unfinished_op_penalty", "churn_cost", "compute_cost", "net_obj",
)
# Pinned historical env records net_obj at 2 decimals and each of the seven
# component terms at 4 decimals.  The worst-case independent rounding error is
# therefore 0.005 + 7 * 0.00005; the small numeric guard covers binary float sum
# drift only, not a wider modelling tolerance.
COST_ROUNDING_TOLERANCE = 0.005 + (len(COST_FIELDS) - 1) * 0.00005 + 1e-8


def _is_urgent_pending(task: Any, tick: int) -> bool:
    status_value = getattr(getattr(task, "status", ""), "value", getattr(task, "status", ""))
    status = str(status_value).lower().rsplit(".", 1)[-1]
    priority_value = getattr(getattr(task, "priority", ""), "value", getattr(task, "priority", ""))
    priority = str(priority_value).lower().rsplit(".", 1)[-1]
    urgent = bool(getattr(task, "is_urgent", False)) or priority in {"urgent", "high", "1"}
    return (urgent and status in {"pending", "unassigned"}
            and int(getattr(task, "release_step", 0)) <= tick
            and not bool(getattr(task, "hidden_until_release", False)))


def _is_urgent_visible(task: Any, tick: int) -> bool:
    status_value = getattr(getattr(task, "status", ""), "value", getattr(task, "status", ""))
    status = str(status_value).lower().rsplit(".", 1)[-1]
    priority_value = getattr(getattr(task, "priority", ""), "value", getattr(task, "priority", ""))
    priority = str(priority_value).lower().rsplit(".", 1)[-1]
    return (status not in {"completed", "delivered", "cancelled"}
            and (bool(getattr(task, "is_urgent", False)) or priority in {"urgent", "high", "1"})
            and int(getattr(task, "release_step", 0)) <= tick
            and not bool(getattr(task, "hidden_until_release", False)))


class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_ulong),
        ("PageFaultCount", ctypes.c_ulong),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


class Unavailable(RuntimeError):
    pass


def _plain(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("non-finite result value")
        return value
    if isinstance(value, Path):
        return os.fspath(value)
    if is_dataclass(value) and not isinstance(value, type):
        return _plain(asdict(value))
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_plain(v) for v in value]
    item_fn = getattr(value, "item", None)
    if callable(item_fn):
        return _plain(item_fn())
    raise TypeError(f"non-JSON value: {type(value).__name__}")


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(_plain(value), sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def _safe_relative(relative: str) -> None:
    parts = PurePosixPath(relative).parts
    if not relative or "\\" in relative or ":" in relative or PurePosixPath(relative).is_absolute() or any(p in {"", ".", ".."} for p in parts):
        raise Unavailable(f"unsafe asset path: {relative}")


def _verify_export(root: Path, manifest_path: Path, expected_sha: str, expected_commit: str) -> dict[str, Any]:
    if not root.is_dir() or not manifest_path.is_file():
        raise Unavailable("historical asset root or manifest is absent")
    if hashlib.sha256(manifest_path.read_bytes()).hexdigest() != expected_sha:
        raise Unavailable("original manifest SHA256 mismatch")
    data = json.loads(manifest_path.read_text(encoding="utf-8"), parse_constant=lambda x: (_ for _ in ()).throw(Unavailable(x)))
    if data.get("schema_version") != "stage-j.asset-manifest.v1" or data.get("source_commit") != expected_commit:
        raise Unavailable("historical manifest schema or pinned commit mismatch")
    assets: dict[str, dict[str, Any]] = {}
    for row in data.get("assets", []):
        relative = str(row["path"])
        _safe_relative(relative)
        path = root.joinpath(*relative.split("/")).resolve(strict=True)
        if not _inside(path, root) or not path.is_file():
            raise Unavailable(f"historical asset escapes root: {relative}")
        raw = path.read_bytes()
        if len(raw) != row["size_bytes"] or hashlib.sha256(raw).hexdigest() != row["sha256"]:
            raise Unavailable(f"historical asset size/SHA256 mismatch: {relative}")
        if relative.casefold() in assets:
            raise Unavailable("case-colliding historical assets")
        assets[relative.casefold()] = row
    if not assets:
        raise Unavailable("empty historical asset manifest")
    return data


def _import_verified(name: str) -> Any:
    path = ROOT.joinpath(*name.split(".")).with_suffix(".py")
    relative = path.relative_to(ROOT).as_posix()
    if relative.casefold() not in MANIFEST_ASSETS:
        raise Unavailable(f"historical module is not in manifest: {name}")
    # The package path extension is fixed up only after this origin check.
    module = importlib.import_module(name)
    actual = Path(getattr(module, "__file__", "")).resolve(strict=True)
    if actual != path.resolve(strict=True):
        raise Unavailable(f"historical module loaded from wrong origin: {name}: {actual}")
    MODULE_ORIGINS[name] = {"path": relative, "sha256": MANIFEST_ASSETS[relative.casefold()]["sha256"]}
    return module


def _checkpoint_path(filename: str | Path, backend: str) -> tuple[Path, str, str]:
    text = os.fspath(filename).replace("\\", "/")
    if text.endswith(".pt"):
        text = text[:-3] + ".npz"
    path = Path(text)
    live = Path(_CONFIG["live_repo_root"]).resolve(strict=True)
    if path.suffix.lower() == ".pt":
        path = path.with_suffix(".npz")
    if not path.is_absolute():
        exported = (ROOT / "amr_sched" / "checkpoints" / path).resolve(strict=False)
        live_candidate = (live / "amr_sched" / "checkpoints" / path).resolve(strict=False)
        path = exported if exported.is_file() or not live_candidate.is_file() else live_candidate
    path = path.resolve(strict=False)
    if path.suffix.lower() != ".npz":
        raise Unavailable(f"only .npz checkpoints are permitted: {filename}")
    historical = (ROOT / "amr_sched" / "checkpoints").resolve(strict=True)
    tracked = (live / "amr_sched" / "checkpoints").resolve(strict=True)
    if _inside(path, historical):
        relative = path.relative_to(ROOT).as_posix()
        entry = MANIFEST_ASSETS.get(relative.casefold())
        if entry is None or not path.is_file():
            raise Unavailable(f"unmanifested or missing historical checkpoint: {relative}")
        provenance = "pinned_f1fc1660_export"
    elif _inside(path, tracked):
        relative = path.relative_to(live).as_posix()
        if not path.is_file():
            raise Unavailable(f"missing live tracked checkpoint: {relative}")
        # Tracked means present in the current Git tree, not a scratch artifact.
        import subprocess
        result = subprocess.run(["git", "ls-files", "--error-unmatch", "--", relative], cwd=live,
                                stdin=subprocess.DEVNULL, capture_output=True, check=False)
        if result.returncode != 0:
            raise Unavailable(f"checkpoint is not tracked in live repository: {relative}")
        entry = None
        provenance = "live_repo_tracked"
    else:
        raise Unavailable(f"checkpoint outside verified export/live tracked roots: {filename}")
    if backend not in {"numpy", "algorithmic"}:
        raise Unavailable(f"unsupported checkpoint backend: {backend}")
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if entry is not None and (len(raw) != entry["size_bytes"] or sha != entry["sha256"]):
        raise Unavailable(f"checkpoint SHA256 mismatch: {relative}")
    return path, sha, provenance


def _resolve_checkpoint(filename: str) -> Path:
    # Registries resolve some unused optional models at import time.  A missing
    # .npz is retained as a fail-closed path and rejected if actually opened.
    try:
        path, _, _ = _checkpoint_path(filename, "numpy")
    except Unavailable as exc:
        if "missing historical checkpoint" not in str(exc) or not str(filename).endswith(".pt"):
            raise
        path = ROOT / "amr_sched" / "checkpoints" / Path(filename).with_suffix(".npz")
    return path


def _load_numpy(path: Any, *args: Any, **kwargs: Any) -> Any:
    if kwargs.get("allow_pickle", False):
        raise Unavailable("pickled checkpoints are forbidden")
    filename = os.fspath(file) if isinstance(file := path, (str, os.PathLike)) else None
    if filename is not None and str(filename).lower().endswith((".npz", ".pt")):
        resolved, sha, provenance = _checkpoint_path(filename, "numpy")
        CHECKPOINTS.append({"path": os.fspath(resolved), "sha256": sha, "provenance": provenance})
        kwargs["allow_pickle"] = False
        return _ORIGINAL_NP_LOAD(os.fspath(resolved), *args, **kwargs)
    return _ORIGINAL_NP_LOAD(path, *args, **kwargs)


def _guarded_open(file: Any, *args: Any, **kwargs: Any) -> Any:
    if isinstance(file, (str, os.PathLike)) and os.fspath(file).lower().endswith(".pt"):
        raise Unavailable(f".pt checkpoint opening is forbidden: {file}")
    return _ORIGINAL_OPEN(file, *args, **kwargs)


def _prepare(payload: dict[str, Any]) -> None:
    global ROOT, MANIFEST, MANIFEST_ASSETS, _ORIGINAL_NP_LOAD, _CONFIG
    _CONFIG = payload
    ROOT = Path(payload["original_asset_root"]).resolve(strict=True)
    manifest_path = Path(payload["original_manifest_path"]).resolve(strict=True)
    MANIFEST = _verify_export(ROOT, manifest_path, payload["original_manifest_sha256"], payload["expected_source_commit"])
    MANIFEST_ASSETS = {str(row["path"]).casefold(): row for row in MANIFEST["assets"]}
    live = Path(payload["live_repo_root"]).resolve(strict=True)
    if not (live / "amr_sched" / "__init__.py").is_file():
        raise Unavailable("live_repo_root is not an AMR checkout")
    if os.fspath(live) not in sys.path:
        sys.path.insert(0, os.fspath(live))
    import amr_sched.cvcr.checkpoints as checkpoints
    cvcr = importlib.import_module("amr_sched.cvcr")
    cvcr_directory = ROOT / "amr_sched" / "cvcr"
    if os.fspath(cvcr_directory) not in cvcr.__path__:
        cvcr.__path__.insert(0, os.fspath(cvcr_directory))
    # Bind BEFORE importing policy_registry or any model consumer.
    checkpoints.resolve_default_checkpoint = _resolve_checkpoint
    import numpy as np
    _ORIGINAL_NP_LOAD = np.load
    np.load = _load_numpy
    builtins.open = _guarded_open
    # Extend only package search paths; live runtime remains authoritative.
    for package in ("amr_sched", "amr_sched.coordination"):
        module = importlib.import_module(package)
        directory = ROOT.joinpath(*package.split("."))
        if directory.is_dir() and os.fspath(directory) not in module.__path__:
            module.__path__.insert(0, os.fspath(directory))
    import amr_sched.baselines as baselines
    import amr_sched.rl as rl
    for package in (baselines, rl):
        package.__path__.clear()
        package.__path__.append(os.fspath(ROOT.joinpath(*package.__name__.split("."))))
    # Pre-load every historical module selected by the manifest, enforcing origin.
    for row in MANIFEST["assets"]:
        relative = row["path"]
        if not relative.endswith(".py") or not relative.startswith(("amr_sched/baselines/", "amr_sched/rl/")):
            continue
        name = relative[:-3].replace("/", ".")
        if name.endswith(".__init__"):
            continue
        _import_verified(name)
    for name in ("amr_sched.scenarios_v10", "amr_sched.scenarios_v13_kitting", "amr_sched.coordination.workshop", "amr_sched.cvcr.v17_event_smdp"):
        if (name.replace(".", "/") + ".py").casefold() in MANIFEST_ASSETS:
            _import_verified(name)


def _rust_required(use_rust: bool) -> None:
    if use_rust:
        from amr_sched.planners.rust_spacetime_astar import is_rust_planner_available
        if not is_rust_planner_available():
            raise Unavailable("use_rust=True but native Rust planner is unavailable; Python fallback forbidden")


def _peak_rss() -> int:
    if os.name == "nt":
        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        process = ctypes.c_void_p(-1)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        get_info = psapi.GetProcessMemoryInfo
        get_info.argtypes = [ctypes.c_void_p, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), ctypes.c_ulong]
        get_info.restype = ctypes.c_int
        if not get_info(process, ctypes.byref(counters), counters.cb):
            raise Unavailable("GetProcessMemoryInfo failed")
        return int(counters.PeakWorkingSetSize)
    import resource
    return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * (1024 if sys.platform != "darwin" else 1)


def _probe() -> dict[str, Any]:
    _rust_required(True)
    return {"python": platform.python_version(), "rust_planner_available": True,
            "hybrid_runtime": "current_shared_runtime_plus_pinned_f1fc1660_baselines_rl",
            "historical_modules": MODULE_ORIGINS, "actuation_enabled": False, "field_acceptance": False,
            "formal_acceptance": False, "no_T2_claim": True}


def _observable(env: Any) -> dict[str, Any]:
    sim = env.sim
    tick = int(sim._step_cursor)
    visible = [t for t in sim.tasks if int(t.release_step) <= tick and not bool(getattr(t, "hidden_until_release", False))]
    due = [float(t.due_step) - tick for t in visible if getattr(t, "due_step", None) is not None and math.isfinite(float(t.due_step))]
    distances: list[float] = []
    for task in visible:
        travel = sim.network.shortest_travel_times(task.pickup, 3.0)
        if task.dropoff in travel:
            distances.append(float(travel[task.dropoff]))
    result = {
        "n_released_tasks": len(visible),
        "n_visible_urgent": sum(_is_urgent_visible(t, tick) for t in visible),
        "mean_visible_due_slack": sum(due) / len(due) if due else 0.0,
        "visible_due_count": len(due),
        "mean_visible_free_flow_dist": sum(distances) / len(distances) if distances else 0.0,
        "free_flow_count": len(distances),
    }
    result["initial_obs_sha256"] = _digest(result)
    return result


def _scenario_digest(env: Any) -> str:
    from amr_sched.baselines.policy_registry import _scenario_digest as digest
    return str(digest(env))


def _state_fingerprint(env: Any) -> str:
    sim = env.sim
    channels = (
        "_pinned_task_agv", "_admitted_agvs", "_traffic_weights_q3", "_traffic_cutoff_step",
        "_guide_corridors", "_guide_pen_q3", "_op_priorities", "_load_end", "_drop_end",
        "_drop_arrive", "_blocked_since", "_fleet_revision", "_reservation_revision", "_production_revision",
    )
    reservations = getattr(sim, "_res", None)
    reservation_state = None if reservations is None else {
        "count": reservations.total_reservations(), "pins": reservations.pins(),
        "nodes": getattr(reservations, "_node", {}), "edges": getattr(reservations, "_edge", {}),
    }
    return _digest({
        "tasks": sorted((t.task_id, t.assigned_agv, str(t.status), getattr(t, "dropoff", None),
                         getattr(t, "assigned_step", None), getattr(t, "pickup_step", None),
                         getattr(t, "complete_step", None)) for t in sim.tasks),
        "queues": sorted((aid, tuple(q)) for aid, q in getattr(sim, "_pinned_task_queues", {}).items()),
        "ops": sorted((o.op_id, o.bay_id, o.crew_id, o.started, o.end_step) for o in env.tracker.operations),
        "agvs": [(a.agv_id, a.cur_task, str(a.state), a.route, a.depart_step) for a in getattr(sim, "agvs", [])],
        "jobs": getattr(sim, "_jobs", {}), "reservations": reservation_state,
        "channels": {name: getattr(sim, name, None) for name in channels},
        "cursor": int(sim._step_cursor),
    })


def _churn_upper_bound(env: Any, proposal: Any) -> tuple[int, dict[str, Any]]:
    if proposal is None:
        return 0, {"assignments": 0, "urgent": 0, "operations": 0, "demotions": 0}
    sim = env.sim
    tick = int(sim._step_cursor)
    proposed = dict(getattr(proposal, "proposed_assignment", {}) or {})
    queues = getattr(proposal, "proposed_task_sequences", None)
    if queues is None:
        queues = getattr(proposal, "proposed_pinned_task_queues", None) or {}
    current = {t.task_id: t.assigned_agv for t in sim.tasks if t.assigned_agv is not None}
    changed = {tid for tid, old in current.items() if tid in proposed and proposed[tid] != old}
    demoted: set[str] = set()
    for aid, queue in queues.items():
        if queue:
            queue_ids = {str(tid) for tid in queue}
            changed.update(tid for tid in queue_ids if tid in current and current[tid] != aid)
            demoted.update(tid for tid, owner in current.items() if owner == aid and tid != str(queue[0]))
    urgent = {
        task.task_id for task in sim.tasks
        if task.task_id in proposed and task.assigned_agv is None and _is_urgent_pending(task, tick)
    }
    ops = 0
    proposed_bays = getattr(proposal, "proposed_bays", {}) or {}
    proposed_crews = getattr(proposal, "proposed_crews", {}) or {}
    for op in env.tracker.operations:
        if bool(getattr(op, "started", False)):
            continue
        if proposed_bays.get(op.op_id, op.bay_id) != op.bay_id or proposed_crews.get(op.op_id, op.crew_id) != op.crew_id:
            ops += 1
    bound = len(changed | demoted) + len(urgent) + ops
    return bound, {"assignments": len(changed), "urgent": len(urgent), "operations": ops, "demotions": len(demoted), "uncounted_assignment_channels": False}


def _install_budget_guard(env: Any) -> None:
    if bool(env.allow_kitting_shortcut):
        raise Unavailable("change-budget mode requires allow_kitting_shortcut=False")
    owner = env.owner
    original = owner.validate_and_commit
    spent = 0

    def guarded(proposal: Any, **kwargs: Any) -> Any:
        nonlocal spent
        before = _state_fingerprint(env)
        upper, detail = _churn_upper_bound(env, proposal)
        _CONTROL_STATS["conservative_upper_bound_sum"] += upper
        if upper > 2 or upper + spent > 8:
            _CONTROL_STATS["conservative_budget_vetoes"] += 1
            receipt = owner._reject(int(env.sim._step_cursor), proposal, ["J_CHANGE_BUDGET"])
            if _state_fingerprint(env) != before:
                raise RuntimeError("J_CHANGE_BUDGET rejection mutated state")
            _CONTROL_STATS["budget_rejection_atomicity_checks"] += 1
            return receipt
        previous_log_count = len(env.decision_logs)
        old_bays = {op.op_id: op.bay_id for op in env.tracker.operations}
        old_crews = {op.op_id: op.crew_id for op in env.tracker.operations}
        before_assign = {t.task_id: t.assigned_agv for t in env.sim.tasks if t.assigned_agv is not None}
        proposed_assignment = set(getattr(proposal, "proposed_assignment", {}) or {})
        urgent_candidates = {task.task_id for task in env.sim.tasks
                            if task.task_id in proposed_assignment and _is_urgent_pending(task, int(env.sim._step_cursor))}
        before_queues = {aid: tuple(q) for aid, q in getattr(env.sim, "_pinned_task_queues", {}).items()}
        # Legacy appends decision_logs only after validate_and_commit returns;
        # compute the accepted diff directly from live state.
        receipt = original(proposal, **kwargs)
        if not receipt.accepted:
            if _state_fingerprint(env) != before:
                raise RuntimeError("rejected commit mutated state")
            _CONTROL_STATS["rejected_commit_atomicity_checks"] += 1
            return receipt
        if receipt.accepted:
            after_assign = {t.task_id: t.assigned_agv for t in env.sim.tasks if t.assigned_agv is not None}
            actual = sum(tid in before_assign and before_assign[tid] != after_assign.get(tid) for tid in before_assign)
            actual += sum(tid in urgent_candidates and tid in after_assign for tid in urgent_candidates)
            actual += sum(op.bay_id != old_bays.get(op.op_id) or op.crew_id != old_crews.get(op.op_id) for op in env.tracker.operations)
            _CONTROL_STATS["spent_churn"] = spent + actual
            spent += actual
            _CONTROL_STATS["accepted_step_churn"] += actual
            if actual > upper:
                _CONTROL_STATS["conservative_bound_violations"] += 1
                raise RuntimeError("accepted step churn exceeded the conservative bound")
            after_queues = {aid: tuple(q) for aid, q in getattr(env.sim, "_pinned_task_queues", {}).items()}
            _CONTROL_STATS["queue_only_edits"] += sum(before_queues.get(aid) != after_queues.get(aid) for aid in set(before_queues) | set(after_queues))
            _CONTROL_STATS["live_repairs"] += len(getattr(proposal, "proposed_live_repairs", {}) or {})
            _CONTROL_STATS["decision_log_pending_at_commit"] += int(len(env.decision_logs) == previous_log_count)
        _CONTROL_STATS["spent_churn"] = spent
        return receipt
    owner.validate_and_commit = guarded
    env._stage_j_original_validate_and_commit = original


def _make_control_env(policy: str, seed: int, max_steps: int, use_rust: bool, backend: str, allow_untrained: bool,
                      allow_missing_pgmpo: bool, mode: str) -> tuple[Any, Any, Any, Any]:
    from amr_sched.baselines.policy_registry import create_discrete_policy_env
    _rust_required(use_rust)
    if backend != "numpy" or allow_untrained or allow_missing_pgmpo:
        raise Unavailable("only strict numpy trained checkpoints are supported")
    construction_start = time.perf_counter_ns()
    kind, ctrl, env = create_discrete_policy_env(
        policy, seed=seed, max_steps=max_steps, use_rust=use_rust, p2_cfg=None,
        execution_aware=True, p4_choke_robust=True, backend=backend,
        allow_untrained=False, allow_missing_pgmpo=False,
    )
    construction_ms = (time.perf_counter_ns() - construction_start) / 1e6
    if mode == "unified_change_budget":
        # reset creates a new owner, so reset must be decorated before invocation.
        original_reset = env.reset

        def reset_and_guard(*args: Any, **kwargs: Any) -> Any:
            result = original_reset(*args, **kwargs)
            _install_budget_guard(env)
            return result
        env.reset = reset_and_guard
    return kind, ctrl, env, construction_ms


def _freeze_action(env: Any, action: int, last_attempt: int, current_obs: Any = None) -> tuple[int, int]:
    from amr_sched.rl import ACTION_KEEP
    spec = env._decode_selected_action(action)
    if spec.is_replan and action != ACTION_KEEP:
        now_tick = int(env.sim._step_cursor)
        if now_tick - last_attempt < 32:
            if current_obs is None:
                getter = getattr(env, "get_observation", None)
                if not callable(getter):
                    raise Unavailable("freeze window requires the environment's current observation")
                current_obs = getter()
            mask = env._current_mask(current_obs)
            if mask is None or len(mask) <= ACTION_KEEP or int(mask[ACTION_KEEP]) != 1:
                raise Unavailable("freeze window cannot establish a valid current ACTION_KEEP mask")
            _CONTROL_STATS["freeze_window_remaps"] += 1
            return int(ACTION_KEEP), last_attempt
        _CONTROL_STATS["attempted_replans"] += 1
        return action, now_tick
    return action, last_attempt


def _build_stage_j_scenario(topology: str, seed: int) -> Any:
    module = __import__("amr_sched.scenarios_v10", fromlist=["build_v10_stress_scenario"])
    builder = module.build_v10_stress_scenario
    try:
        return builder(topology, seed, scenario_version="v3")
    except TypeError as exc:
        if "scenario_version" not in str(exc) or "unexpected keyword" not in str(exc):
            raise
        # The pinned Wave 1 builder hard-codes the same canonical v3 literal.
        return builder(topology, seed)


def _cost_values(row: dict[str, Any]) -> dict[str, float]:
    return {name: float(row[name]) for name in COST_FIELDS}


def _cost_parity(native: dict[str, Any], accounting: dict[str, Any], tolerance: float = .005) -> dict[str, bool]:
    parity: dict[str, bool] = {}
    for name in COST_FIELDS:
        native_value = float(native[name])
        accounting_value = float(accounting[name])
        parity[f"cost_{name}"] = math.isfinite(native_value) and math.isfinite(accounting_value) \
            and abs(native_value - accounting_value) <= tolerance
    return parity


@contextmanager
def _proposal_commit_wall_timing() -> Iterator[dict[str, Any]]:
    """Sample real wall time at the pinned env's existing compute boundaries."""
    env_module = importlib.import_module("amr_sched.rl.env")
    step = env_module.AMRReschedulingEnv.step
    source_path = Path(env_module.__file__)
    tree = ast.parse(source_path.read_text(encoding="utf-8"))
    targets = {"t_p0": "proposal_start", "propose_ms": "proposal_end",
               "t_c0": "commit_start", "validate_commit_ms": "commit_end"}
    boundaries: dict[int, str] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name) or target.id not in targets:
            continue
        if any(isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
               and call.func.id == "_cvcr_now_s" for call in ast.walk(node.value)):
            boundaries[node.lineno] = targets[target.id]
    if set(boundaries.values()) != set(targets.values()):
        raise Unavailable("cannot identify all pinned proposal/commit timing boundaries")
    original_clock = env_module._cvcr_now_s
    starts: dict[str, int] = {}
    per_tick: dict[int, float] = {}
    result: dict[str, Any] = {"per_tick_ms": per_tick, "clock": "time.perf_counter_ns"}

    def measured_clock() -> float:
        caller = sys._getframe(1)
        phase = boundaries.get(caller.f_lineno) if caller.f_code is step.__code__ else None
        if phase is not None:
            wall_ns = time.perf_counter_ns()
            name, edge = phase.rsplit("_", 1)
            if edge == "start":
                starts[name] = wall_ns
            else:
                started_ns = starts.pop(name, None)
                if started_ns is None:
                    raise RuntimeError("unmatched proposal/commit timing boundary")
                env = caller.f_locals["self"]
                tick = int(env.sim._step_cursor)
                per_tick[tick] = per_tick.get(tick, 0.0) + (wall_ns - started_ns) / 1e6
        return original_clock()

    env_module._cvcr_now_s = measured_clock
    try:
        yield result
    finally:
        env_module._cvcr_now_s = original_clock
    if starts:
        raise RuntimeError("unfinished proposal/commit timing boundary")


def _run_episode(instance: dict[str, Any]) -> dict[str, Any]:
    from amr_sched.baselines.policy_registry import run_discrete_episode

    from amr_sched.cvcr.auditor import IndependentAuditor
    from amr_sched.rl import compute_expert_v9_state, compute_expert_v10_action_mask
    policy = str(instance["expert"])
    seed, topology, mode = int(instance["seed"]), str(instance["topology"]), str(instance["mode"])
    scenario = _build_stage_j_scenario(topology, seed)
    if mode == "native":
        wrapper_started = time.perf_counter_ns()
        with _proposal_commit_wall_timing() as native_wall:
            result = run_discrete_episode(
                policy, copy.deepcopy(scenario), seed=seed, max_steps=500, use_rust=True, p2_cfg=None,
                execution_aware=True, p4_choke_robust=True, clock_mode="virtual", virtual_poll_ms=0.002,
                backend="numpy", allow_untrained=False, allow_missing_pgmpo=False, include_decision_latencies=True,
            )
        wrapper_wall_ms = (time.perf_counter_ns() - wrapper_started) / 1e6
        accounting_started = time.perf_counter_ns()
        exact = _run_episode({**instance, "mode": "_accounting"})
        accounting_wall_ms = (time.perf_counter_ns() - accounting_started) / 1e6
        parity = {key: result.get(key) == exact.get(key) for key in (
            "scenario_sha", "audit_passed", "audit_issues", "terminated", "truncated",
            "replans", "churn", "task_comp", "prod_comp",
        )}
        parity.update(_cost_parity(result, exact))
        if not all(parity.values()):
            raise RuntimeError(f"native wrapper parity failed before cost canonicalization: {parity}")
        native_costs = _cost_values(result)
        accounting_costs = _cost_values(exact)
        exact_sum = sum(accounting_costs[name] for name in COST_FIELDS[:-1])
        result["native_cost_terms"] = native_costs
        result["accounting_cost_terms"] = accounting_costs
        result["native_reported_net_obj"] = native_costs["net_obj"]
        result["accounting_reported_net_obj"] = accounting_costs["net_obj"]
        result["canonical_cost_source"] = "independent_accounting_after_parity"
        result["cost_rounding_tolerance"] = COST_ROUNDING_TOLERANCE
        result["cost_parity_checked_before_canonicalization"] = True
        accounting_rounding_delta = abs(exact_sum - accounting_costs["net_obj"])
        independent_cost_sum_error = abs(sum(native_costs[name] for name in COST_FIELDS[:-1]) - exact_sum)
        if independent_cost_sum_error > .0005:
            raise RuntimeError(f"independent cost terms disagree with canonical sum: {independent_cost_sum_error}")
        if accounting_rounding_delta > COST_ROUNDING_TOLERANCE:
            raise RuntimeError(f"accounting cost identity exceeds rounding tolerance: {accounting_rounding_delta}")
        result["_cost_validation"] = {
            "legacy_reported_net_obj": accounting_costs["net_obj"],
            "legacy_rounding_delta": accounting_rounding_delta,
            "cost_sum_err": independent_cost_sum_error,
            "canonical_cost_source": "independent_accounting_after_parity",
        }
        # Persist the independently computed accounting values only after the
        # complete pre-overwrite parity check has passed.
        for name in COST_FIELDS[:-1]:
            result[name] = accounting_costs[name]
        result["net_obj"] = exact_sum
        result["native_wrapper_parity"] = parity
        result["control_stats"] = exact["control_stats"]
        for name in (
            "n_released_tasks", "n_visible_urgent", "mean_visible_due_slack", "visible_due_count",
            "mean_visible_free_flow_dist", "free_flow_count", "initial_obs_sha256", "construction_wall_ms",
        ):
            result[name] = exact[name]
        native_decisions = list(native_wall["per_tick_ms"].values())
        result["proposal_commit_wall_ms_total"] = sum(native_decisions)
        result["proposal_commit_wall_latencies_ms"] = native_decisions
        result["proposal_commit_timing_scope"] = "perf_counter_ns_at_env_proposal_commit_boundaries"
        result["selector_inference_wall_ms_total"] = exact["selector_inference_wall_ms_total"]
        result["selector_timing_scope"] = "partial_independent_accounting_replay_controller_select_action_only"
        for name in ("decision_wall_ms_p50", "decision_wall_ms_p95", "decision_wall_ms_p99"):
            result[name] = exact[name]
        result["episode_wall_ms"] = wrapper_wall_ms
        result["accounting_wall_ms"] = accounting_wall_ms
        result["combined_wall_ms"] = wrapper_wall_ms + accounting_wall_ms
        result["scenario_version"] = SCENARIO_VERSION
        result["scenario_sha_match"] = bool(result.get("scenario_sha") == exact.get("scenario_sha"))
        return result
    started = time.perf_counter_ns()
    kind, ctrl, env, construction_ms = _make_control_env(policy, seed, 500, True, "numpy", False, False, mode)
    obs, info = env.reset(seed=seed, options={"scenario_tuple": copy.deepcopy(scenario)})
    if str(env.scenario_version) != SCENARIO_VERSION:
        raise Unavailable("scenario_version is not the canonical v3")
    obs_sha = _observable(env)
    scenario_sha = _scenario_digest(env)
    selector_times: list[float] = []
    terminated = truncated = False
    last_attempt = -10**9
    from amr_sched.cvcr.clock import virtual_clock_scope
    with virtual_clock_scope(poll_ms=0.002), _proposal_commit_wall_timing() as control_wall:
        try:
            while not (terminated or truncated):
                if kind == "rule_v10":
                    features = compute_expert_v9_state(env.sim, env.tracker, last_replan_tick=env.last_replan_tick,
                                                         recent_conflict_ticks=env.recent_conflict_ticks, decision_logs=env.decision_logs)
                    step_info = dict(info, action_mask=compute_expert_v10_action_mask(env.sim, env.last_replan_tick))
                elif kind == "v18":
                    features, step_info = ctrl.observe(env, obs), info
                else:
                    features, step_info = env.get_expert_v12_obs(obs), info
                selector_started = time.perf_counter_ns()
                action = ctrl.select_action(features, step_info, sim=env.sim)
                selector_times.append((time.perf_counter_ns() - selector_started) / 1e6)
                monitor = getattr(env, "_pdg_monitor", None)
                if monitor is not None:
                    action = int(monitor.observe_and_maybe_escalate(
                        env, step_info, action, proposer=getattr(env, "_raw_external_proposer", None),
                    ))
                if mode == "unified_freeze_window":
                    action, last_attempt = _freeze_action(env, action, last_attempt, obs)
                obs, _, terminated, truncated, info = env.step(action)
        finally:
            original = getattr(env, "_stage_j_original_validate_and_commit", None)
            if original is not None:
                env.owner.validate_and_commit = original
    metrics = env.compute_episode_metrics()
    audit = IndependentAuditor.audit_simulation_run(env.sim, env.tracker.operations, require_trajectory=True)
    proposal_commit_times = list(control_wall["per_tick_ms"].values())
    result = {"policy": policy, "requested_policy": policy, "seed": seed, "scenario_sha": scenario_sha,
              "scenario_version": SCENARIO_VERSION, "scenario_sha_match": True,
              "audit_passed": bool(audit.pass_audit), "audit_issues": list(audit.issues),
              "terminated": bool(terminated), "truncated": bool(truncated),
              "decision_count": len(selector_times), "ticks": int(audit.total_steps), "comp100": bool(audit.total_steps <= 500),
              "checkpoint_sha256": env._policy_checkpoint_sha256, "inference_backend": env._policy_inference_backend,
              "construction_wall_ms": construction_ms, "episode_wall_ms": (time.perf_counter_ns() - started) / 1e6,
              "proposal_commit_wall_ms_total": sum(proposal_commit_times),
              "proposal_commit_timing_scope": "perf_counter_ns_at_env_proposal_commit_boundaries",
              "proposal_commit_wall_latencies_ms": proposal_commit_times,
              "selector_inference_wall_ms_total": sum(selector_times),
              "selector_timing_scope": "controller_select_action_only",
              "decision_wall_ms_p50": _percentile(selector_times, .50),
              "decision_wall_ms_p95": _percentile(selector_times, .95), "decision_wall_ms_p99": _percentile(selector_times, .99),
              "proposal_commit_ms_p50": _percentile(proposal_commit_times, .50),
              "proposal_commit_ms_p95": _percentile(proposal_commit_times, .95),
              "proposal_commit_ms_p99": _percentile(proposal_commit_times, .99),
              "decision_latencies_ms": [float(v) for v in selector_times], "control_stats": dict(_CONTROL_STATS),
              **obs_sha}
    for name in ("cmax", "task_tardiness_cost", "op_tardiness_cost", "unfinished_task_penalty", "unfinished_op_penalty", "churn_cost", "compute_cost", "total_obj", "net_obj"):
        result[name] = float(metrics[name])
    result["tardiness"] = float(metrics["total_tardiness"])
    result["churn"] = int(metrics["total_churn"])
    result["replans"] = int(metrics["total_replans"])
    result["task_comp"] = float(metrics["task_completion_rate"])
    result["prod_comp"] = float(metrics["production_completion_rate"])
    result["compute_ms"] = float(metrics["total_compute_ms"])
    result["transaction_rejections"] = sum(not row["receipt_accepted"] for row in env.decision_logs)
    result["queue_edits"] = sum(int(row["queue_reorders"]) for row in env.decision_logs)
    result["live_repairs"] = sum(int(row["live_repair_count"]) for row in env.decision_logs)
    result["fallback"] = False
    result["python_fallback"] = False
    result["pdg_alerts"] = len(getattr(getattr(env, "_pdg_monitor", None), "alert_ticks", ()))
    result["pdg_escalations"] = len(getattr(getattr(env, "_pdg_monitor", None), "escalation_ticks", ()))
    return result


def _percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[math.ceil(q * len(ordered)) - 1]


def _finish_episode(row: dict[str, Any], instance: dict[str, Any]) -> dict[str, Any]:
    validation = row.pop("_cost_validation", None)
    if validation is None:
        terms = COST_FIELDS[:-1]
        exact_sum = sum(float(row[name]) for name in terms)
        reported_net_obj = float(row["net_obj"])
        legacy_rounding_delta = abs(exact_sum - reported_net_obj)
        if legacy_rounding_delta > COST_ROUNDING_TOLERANCE:
            raise RuntimeError(
                f"legacy cost identity exceeds documented rounding tolerance: {legacy_rounding_delta}"
            )
        row["legacy_reported_net_obj"] = reported_net_obj
        row["legacy_rounding_delta"] = legacy_rounding_delta
        row["canonical_cost_source"] = "environment_metrics"
        row["net_obj"] = exact_sum
        row["cost_sum_err"] = 0.0
    else:
        if not bool(validation.get("canonical_cost_source")):
            raise RuntimeError("missing canonical cost source after independent parity")
        row["legacy_reported_net_obj"] = float(validation["legacy_reported_net_obj"])
        row["legacy_rounding_delta"] = float(validation["legacy_rounding_delta"])
        row["cost_sum_err"] = float(validation["cost_sum_err"])
        row["canonical_cost_source"] = str(validation["canonical_cost_source"])
    row.update({
        "schema_version": instance.get("schema_version", "stage-j.wave2.v1"),
        "row_id": instance.get("row_id", f"{instance['seed']}:{instance['topology']}:{instance['expert']}:{instance['mode']}"),
        "actuation_enabled": False,
        "topology": instance["topology"], "seed": int(instance["seed"]), "mode": instance["mode"],
        "expert": instance["expert"], "status": "OK", "checkpoint_provenance": CHECKPOINTS.copy(),
        "pt_load_count": 0, "use_rust": True, "backend": "numpy", "allow_untrained": False,
    })
    return row


def _run_batch(payload: dict[str, Any]) -> dict[str, Any]:
    _rust_required(True)
    rows = []
    for instance in payload["instances"]:
        policy = str(instance["expert"])
        _CONTROL_STATS.clear()
        before = len(CHECKPOINTS)
        raw_row = _run_episode(instance)
        # Historical modules cache loaded weights in memory.  Preserve the
        # verified checkpoint hashes actually loaded for this policy in this
        # isolated process, instead of reporting an empty list for later rows.
        loaded = _POLICY_CHECKPOINTS.setdefault(policy, {})
        for item in CHECKPOINTS[before:]:
            key = (str(item["path"]), str(item["sha256"]), str(item["provenance"]))
            loaded[key] = item
        CHECKPOINTS[:] = list(loaded.values())
        rows.append(_finish_episode(raw_row, instance))
    return {"rows": rows, "batch_peak_rss_bytes": _peak_rss(), "checkpoint_provenance": list(CHECKPOINTS),
            "hybrid_runtime": "current_shared_runtime_plus_pinned_f1fc1660_baselines_rl"}


def _measure_selector_t0(payload: dict[str, Any]) -> dict[str, Any]:
    """Reconstruct J-C t0 states and measure each held-out fitted selector path."""
    import numpy as np

    from amr_sched.stage_j.complementarity import (
        FEATURE_NAMES,
        PRIOR_FIXED,
        TIMING_SAMPLES,
        TIMING_SCHEMA,
        TIMING_WARMUP_RUNS,
        fit_selectors,
        lookup_topology,
        predict_instance,
        prepare_instances,
        rows_identity,
        select_knn,
        selector_implementation_identity,
        selector_model_identity,
        timing_evidence_identity,
    )
    rows = payload.get("rows")
    if not isinstance(rows, list):
        raise Unavailable("selector timing requires complete J-C rows")
    instances, errors = prepare_instances(rows)
    if errors or len(instances) != 60:
        raise Unavailable(f"selector timing requires complete J-C evidence: {errors}")
    input_sha = payload.get("jc_input_sha256")
    if not isinstance(input_sha, str) or len(input_sha) != 64 or any(c not in "0123456789abcdef" for c in input_sha):
        raise Unavailable("selector timing requires the J-C input file SHA256")
    if payload.get("jc_rows_sha256") != rows_identity(rows):
        raise Unavailable("selector timing J-C rows identity mismatch")
    implementation = selector_implementation_identity()
    if payload.get("implementation") != implementation:
        raise Unavailable("selector timing implementation identity mismatch")
    worker_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    if worker_sha != implementation["legacy_worker_sha256"]:
        raise Unavailable("staged selector timing worker differs from the bound live worker")
    models = {fold: fit_selectors([i for i in instances if i.fold != fold]) for fold in range(5)}
    references = {(str(row["topology"]), int(row["seed"])): row for row in rows
                  if row.get("mode") == "native" and row.get("expert") == PRIOR_FIXED}
    evidence: dict[str, Any] = {
        "schema_version": TIMING_SCHEMA, "jc_input_sha256": input_sha,
        "jc_rows_sha256": rows_identity(rows), "implementation": implementation,
        "historical_source_commit": str(MANIFEST["source_commit"]),
        "original_manifest_sha256": _CONFIG["original_manifest_sha256"],
        "clock": "time.perf_counter_ns", "sample_count": TIMING_SAMPLES, "warmup_runs": TIMING_WARMUP_RUNS,
        "python_version": platform.python_version(), "platform": platform.platform(), "numpy_version": np.__version__,
        "clock_resolution_s": time.get_clock_info("perf_counter").resolution,
        "knn_timing_scope": "raw_t0_observable_extraction_feature_vector_train_transform_and_knn_choice",
        "topology_timing_scope": "fitted_topology_rule_lookup_only",
        "reconstruction": "unchanged J-C v3 scenario builder and strict rule_v10 env reset",
        "actuation_enabled": False, "records": [],
    }
    for instance in instances:
        key = (instance.topology, instance.seed)
        reference = references[key]
        scenario = _build_stage_j_scenario(instance.topology, instance.seed)
        _, _, env, _ = _make_control_env("rule_v10", instance.seed, 500, True, "numpy", False, False, "_selector_timing")
        env.reset(seed=instance.seed, options={"scenario_tuple": copy.deepcopy(scenario)})
        if str(env.scenario_version) != "v3" or int(env.sim._step_cursor) != 0:
            raise Unavailable(f"selector timing reconstruction is not canonical v3 t0: {key}")
        scenario_sha = _scenario_digest(env)
        observed = _observable(env)
        if scenario_sha != reference.get("scenario_sha") or observed["initial_obs_sha256"] != reference.get("initial_obs_sha256"):
            raise Unavailable(f"selector timing reconstruction SHA mismatch: {key}")
        features = np.array([float(observed[name]) for name in FEATURE_NAMES])
        if not np.array_equal(features, instance.features):
            raise Unavailable(f"selector timing reconstruction observable mismatch: {key}")
        model = models[instance.fold]
        expected = predict_instance(model, instance)

        def choose_from_raw_t0() -> tuple[int, dict[str, Any]]:
            current = _observable(env)
            vector = np.array([float(current[name]) for name in FEATURE_NAMES], dtype=float)
            return select_knn(model, instance.topology, vector), current

        for _ in range(TIMING_WARMUP_RUNS):
            choose_from_raw_t0()
            lookup_topology(model, instance.topology)
        knn_samples: list[int] = []
        topology_samples: list[int] = []
        for _ in range(TIMING_SAMPLES):
            started_ns = time.perf_counter_ns()
            chosen, sample_observed = choose_from_raw_t0()
            knn_samples.append(time.perf_counter_ns() - started_ns)
            if chosen != expected["knn5_within_topology"] or sample_observed != observed:
                raise Unavailable(f"selector timing raw t0 path changed during sampling: {key}")
            started_ns = time.perf_counter_ns()
            topology_choice = lookup_topology(model, instance.topology)
            topology_samples.append(time.perf_counter_ns() - started_ns)
            if topology_choice != expected["topology_rule"]:
                raise Unavailable(f"selector timing topology lookup changed during sampling: {key}")
        evidence["records"].append({
            "seed": instance.seed, "topology": instance.topology, "fold": instance.fold, "raw_tick": 0,
            "scenario_version": "v3", "scenario_sha": scenario_sha, "scenario_sha_matched": True,
            "initial_obs_sha256": observed["initial_obs_sha256"], "initial_obs_sha_matched": True,
            "observables": {name: value for name, value in observed.items() if name != "initial_obs_sha256"},
            "model_sha256": selector_model_identity(model),
            "knn_prediction": expected["knn5_within_topology"], "topology_prediction": expected["topology_rule"],
            "knn_samples_ns": knn_samples, "knn_median_ns": sorted(knn_samples)[TIMING_SAMPLES // 2],
            "topology_lookup_samples_ns": topology_samples,
            "topology_lookup_median_ns": sorted(topology_samples)[TIMING_SAMPLES // 2],
        })
    evidence["evidence_sha256"] = timing_evidence_identity(evidence)
    return evidence


def _pdg_probe(payload: dict[str, Any]) -> dict[str, Any]:
    from amr_sched.baselines.policy_registry import create_discrete_policy_env
    result = []
    for policy in payload.get("experts", ["V20_NAJS", "V20_1_NAJS", "rule_v10"]):
        kind, ctrl, env = create_discrete_policy_env(policy, seed=91991, use_rust=True, backend="numpy",
                                                      allow_untrained=False, allow_missing_pgmpo=False)
        env.reset(seed=91991, options={"scenario_tuple": _build_stage_j_scenario("ring", 91991)})
        monitor = env._pdg_monitor
        result.append({"expert": policy, "monitor_type": type(monitor).__name__ if monitor is not None else None,
                       "monitor_count": int(monitor is not None), "construction_count": int(monitor is not None),
                       "review_count": 0, "escalation_count": 0, "state_mutation_count": 0,
                       "owner": "AMRReschedulingEnv" if monitor is not None else None,
                       "checkpoint_provenance": CHECKPOINTS.copy()})
    return {"probes": result, "hybrid_runtime": "current_shared_runtime_plus_pinned_f1fc1660_baselines_rl"}


def _dispatch(operation: str, payload: dict[str, Any]) -> dict[str, Any]:
    if operation == "probe":
        return _probe()
    if operation == "pdg_probe":
        _rust_required(True)
        return _pdg_probe(payload)
    if operation == "run_batch":
        return _run_batch(payload)
    if operation == "measure_selector_t0":
        _rust_required(True)
        return _measure_selector_t0(payload)
    raise ValueError(f"unsupported operation: {operation}")


def main() -> int:
    # Keep protocol text streams in UTF-8 on every platform, then quarantine
    # accidental library prints on stderr.
    reconfigure_in = getattr(sys.stdin, "reconfigure", None)
    if callable(reconfigure_in):
        reconfigure_in(encoding="utf-8")
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    output = sys.stdout
    sys.stdout = sys.stderr
    try:
        request = json.load(sys.stdin, parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
        if request.get("schema_version") != "stage-j.legacy-request.v1" or request.get("actuation_enabled") is not False:
            raise ValueError("invalid request envelope")
        payload = dict(request["payload"])
        _prepare(payload)
        body = _dispatch(str(request["operation"]), payload)
        response = {"schema_version": "stage-j.legacy-result.v1", "status": "OK", "payload": _plain(body), "error": None}
    except Unavailable as exc:
        response = {"schema_version": "stage-j.legacy-result.v1", "status": "UNAVAILABLE", "payload": None,
                    "error": {"type": "dependency_unavailable", "message": str(exc), "details": {}}}
    except Exception as exc:
        traceback.print_exc(file=sys.stderr)
        response = {"schema_version": "stage-j.legacy-result.v1", "status": "ERROR", "payload": None,
                    "error": {"type": type(exc).__name__, "message": str(exc), "details": {}}}
    output.write(json.dumps(response, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")))
    output.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
