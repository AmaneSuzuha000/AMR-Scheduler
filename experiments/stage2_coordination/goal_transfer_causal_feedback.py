"""Run a paired development-only causal probe through the physical CVCR coordinator."""
from __future__ import annotations

import argparse
from dataclasses import asdict
from hashlib import sha256
from importlib.metadata import version
import json
import math
from pathlib import Path
import sys
from typing import Any

from amr_sched.allocation.greedy import GreedyAllocator
from amr_sched.baselines.policy_registry import build_external_proposer
from amr_sched.cvcr.clock import virtual_clock_scope
from amr_sched.cvcr.physical_bridge import CorridorObstacleReport, PhysicalCVCRCoordinator
from amr_sched.cvcr.policy import CandidateProposal
from amr_sched.cvcr.snapshot import NativeSnapshot, OperationSnapshot
from amr_sched.entities import Agv, Task
from amr_sched.external_execution import ExternalExecution
from amr_sched.network import Network, Node
from amr_sched.planners.spacetime_astar import SpaceTimeAStarPlanner
from amr_sched.simulation import ReschedulePolicy, SimulationConfig, Simulator

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "results/project_acceptance/goal_transfer_causal_feedback_03"
F7_LOCK = "out/v20_1_closure/v20_1_freeze_manifest.json"
POLICIES = ("rule_v10", "V19_ADAPTIVE_RL", "V20_NAJS", "V20_1_NAJS")
SEED = 43129
EDGE = ("G", "J")
WORLD_CLEAR_TICKS = {"early": 64, "early_repeat": 64, "late": 80}
EPOCH, MAX_TICK, BUDGET = 4, 96, 35.0
POSES = {"S": (0, 0), "J": (1, 0), "G": (2, 0)}
PROPOSAL_TELEMETRY = (
    "checkpoint_sha256", "inference_backend", "backend", "best_expert", "best_tag",
    "adaptive_mode", "selected_arm", "chosen_arm", "evaluator_mode", "coupling_score", "phi",
    "pdg_risk_mode", "pdg2_mode", "escalation_level", "blocking_mode", "liveness_class",
    "fallback_keep", "persistent_tabu_duplicate_detected", "persistent_memory_pruned",
    "eval_cnt", "eval_count", "total_candidates_evaluated", "deadline_met",
)
CHECKPOINTS = {
    "V19_ADAPTIVE_RL": "amr_sched/checkpoints/v19/v19_hetero_rl.npz",
    "V20_NAJS": "amr_sched/checkpoints/v20/v20_critic_weights.npz",
    "V20_1_NAJS": "amr_sched/checkpoints/v20/v20_critic_weights.npz",
}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def serial(value: Any) -> Any:
    """Materialize audit data without modifying engine objects or relying on object repr."""
    if isinstance(value, dict):
        return {"->".join(k) if isinstance(k, tuple) else k: serial(v) for k, v in value.items()}
    if isinstance(value, (set, frozenset)):
        return [serial(v) for v in sorted(value)]
    if isinstance(value, (list, tuple)):
        return [serial(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return {"nonfinite_float": str(value)}
    return value


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def checkpoint_digests() -> dict[str, str]:
    return {
        p.relative_to(ROOT).as_posix(): digest(p)
        for p in sorted((ROOT / "amr_sched/checkpoints").rglob("*"))
        if p.is_file() and p.relative_to(ROOT / "amr_sched/checkpoints").parts[0] != "stage2"
    }


def proposal_payload(proposal: CandidateProposal) -> dict:
    data = asdict(proposal)
    data["telemetry"] = {k: proposal.telemetry[k] for k in PROPOSAL_TELEMETRY if k in proposal.telemetry}
    return serial(data)


class ObservedProposer:
    """Record actual coordinator arguments; delegate all auxiliary APIs to the registered proposer."""

    def __init__(self, proposer: Any, sim: Simulator) -> None:
        self.proposer, self.sim = proposer, sim
        self.record: dict | None = None

    def __getattr__(self, key: str) -> Any:
        return getattr(self.proposer, key)

    def __call__(self, snapshot: NativeSnapshot, network: Network, *, budget_ms: float) -> CandidateProposal:
        require(self.record is None, "unexpected second proposal in one coordinator turn")
        snap = asdict(snapshot)
        # Host clock metadata is retained on the real argument; it is not part of the
        # stable snapshot digest, and frozen decision budgets use the virtual work clock.
        snap.pop("now_monotonic")
        pdg = serial(getattr(self.proposer, "_active_pdg", None))
        sim_ref = getattr(self.proposer, "_sim_ref", None)
        require(sim_ref is None or sim_ref is self.sim, "unexpected PDG simulator object")
        ref_state = None if sim_ref is None else serial({
            "closed_corridors": sim_ref._closed_corridors,
            "corridor_revisions": sim_ref._corridor_revisions,
            "has_perturbation_model": sim_ref._perturbation_model is not None,
            "has_physical_executions": bool(sim_ref.executions),
        })
        require(network is self.sim.network, "unexpected policy network")
        proposal = self.proposer(snapshot, network, budget_ms=budget_ms)
        require(snapshot.compute_digest() == proposal.snapshot_digest, "stale raw proposal")
        self.record = {
            "snapshot_digest": proposal.snapshot_digest, "snapshot": serial(snap),
            "active_pdg_context": pdg, "sim_ref_state": ref_state, "budget_ms": budget_ms,
            "raw_proposal": proposal_payload(proposal),
        }
        return proposal


def scenario(policy: str, clear_tick: int) -> dict:
    """`clear_tick` remains in the observational driver, outside all engine inputs."""
    net = Network()
    for name, (x, y) in POSES.items():
        net.add_node(Node(name, x, y))
    net.add_bidirectional("S", "J", 1.0)
    net.add_bidirectional("J", "G", 1.0)
    gate = ExternalExecution("causal-feedback-dev", "R", POSES["S"], source="isolated-sil-script",
                             run_id="causal-feedback-dev", namespace_routes=True)
    sim = Simulator(net, [Task("KIT", "S", "G", release_step=0, due_step=60)],
                    [Agv("R", max_speed=1.0, start_node="S", load_time=2.0, unload_time=2.0)],
                    SpaceTimeAStarPlanner(dt=1.0, max_speed=1.0, seed=SEED), GreedyAllocator(),
                    SimulationConfig(dt=1.0, max_steps=MAX_TICK, planning_horizon=28,
                                     load_time=2.0, unload_time=2.0, reservation_window=0,
                                     idle_retreat=False, deadlock_timeout=0,
                                     reschedule_policy=ReschedulePolicy.NONE), execution=gate)
    sim.reset()
    agv, task = sim.agvs[0], sim.tasks[0]
    operation = OperationSnapshot("OP", ("KIT",), "G", crew_id=1, tool_id=1, proc_steps=3, due_step=70)
    frozen = build_external_proposer(policy, seed=SEED, use_rust=False, backend="numpy", allow_untrained=False)
    require(frozen is not None, f"missing registered proposer for {policy}")
    observed = ObservedProposer(frozen, sim)
    coord = PhysicalCVCRCoordinator(sim, [operation], policy_method=policy, seed=SEED,
                                     budget_ms=BUDGET, epoch_interval=EPOCH, use_rust=False,
                                     enable_belief_estimation=True, external_proposer=observed)
    native_commit = coord.owner.validate_and_commit
    commits: list[dict] = []

    def commit(proposal: CandidateProposal, **kw: Any) -> Any:
        data = proposal_payload(proposal)
        receipt = native_commit(proposal, **kw)
        commits.append({"validated_proposal": data, "receipt": asdict(receipt)})
        return receipt

    coord.owner.validate_and_commit = commit
    rows = []
    for tick in range(MAX_TICK):
        require(tick == sim._step_cursor, "scheduler clock diverged from the observation clock")
        now = float(tick)
        tr = sim._transit.get("R")
        # Accept only observed route identities at or after their native scheduled arrival.
        arrival = gate.command is not None and tr is not None and tick >= tr[3]
        xy = gate.command["target_xy"] if arrival else POSES[agv.cur_node]
        observation = {**gate.envelope(), "seq": gate.last_seq + 1, "timestamp": now,
                       "event": "ARRIVED" if arrival else "POSE", "pose": [*xy, 0.0]}
        movement_receipt = sim.execution_feedback(observation, now)
        require(movement_receipt["accepted"], f"deterministic SIL movement observation rejected: {movement_receipt}")
        # Only the current sensor state crosses this boundary. In particular the
        # real simulator closure set has no timeout, and packet ETA is the frozen
        # belief model's estimate. No schedule or future event enters the coordinator.
        blocked = CorridorObstacleReport(EDGE, source="causal_sil_current_observation") if tick < clear_tick else None
        observed.record = None
        commits.clear()
        report = coord.step_coordination(now, blocked_corridors=[blocked] if blocked else [])
        summary = asdict(report)
        for noise in ("propose_ms", "e2e_ms"):
            summary.pop(noise)
        if observed.record is not None:
            require(bool(report.triggered) and len(commits) == 1, "unlinked proposal and owner receipt")
            cr = commits[0]["receipt"]
            raw = observed.record["raw_proposal"]
            require(raw["policy_id"] == policy and cr["candidate_digest"] == raw["candidate_digest"]
                    and cr["snapshot_digest"] == observed.record["snapshot_digest"]
                    and cr["committed_tick"] == tick and not cr["physical_authorization"]
                    and cr["accepted"] == report.receipt_accepted, "proposal/receipt linkage failed")
        else:
            require(not commits, "owner receipt without an observed proposal")
        state = {"closed_corridors": sim._closed_corridors,
                 "corridor_revisions": sim._corridor_revisions, "blocked_since": sim._blocked_since,
                 "robot_node": agv.cur_node, "task_status": task.status.value, "custody": task.assigned_agv,
                 "gate_state": gate.state, "pins": sim._res.pins()}
        row = serial({"tick": tick, "observed_block": None if blocked is None else asdict(blocked),
                      "movement_observation": observation, "movement_receipt": movement_receipt,
                      "coordination": summary, "decision": observed.record,
                      "owner_transaction": commits[0] if commits else None, "native_state_before_step": state})
        if not sim.is_finished():
            require(sim.step_once(), "scheduler exited before transport termination")
        issued = gate.drain_commands()
        for cmd in issued:
            require(cmd["kind"] == "MOVE" and tuple(sorted(cmd["nodes"])) not in sim._closed_corridors,
                    f"unexpected command or MOVE onto an actually closed corridor: {cmd}")
        row["issued_commands"] = serial(issued)
        rows.append(row)
        if sim.is_finished():
            require(coord.tracker is not None, "production tracker missing")
            coord.tracker.step(sim._step_cursor)
            if task.complete_step is not None and operation.end_step is not None:
                for prod_tick in range(sim._step_cursor, operation.end_step + 1):
                    coord.tracker.step(prod_tick)
                require(coord.tracker.all_done(operation.end_step), "operation did not finish")
                break
    require(task.complete_step is not None and operation.start_step is not None and operation.end_step is not None
            and clear_tick <= task.complete_step < operation.start_step < operation.end_step,
            f"missing native transport/kit completion: {policy} at {clear_tick}")
    return {"adapter": type(frozen).__name__, "trace": rows, "task_done": task.complete_step,
            "operation_started": operation.start_step, "operation_done": operation.end_step,
            "native_corridor_transactions": serial([ev for ev in sim._deviation_log
                 if ev.get("action") in ("stop_then_replan", "corridor_reopened")])}


def first_difference(left: list[dict], right: list[dict]) -> dict | None:
    for x, y in zip(left, right):
        if x != y:
            diff = sorted(k for k in x.keys() | y.keys() if x.get(k) != y.get(k))
            return {"tick": x["tick"], "fields": diff}
    if len(left) != len(right):
        return {"lengths": [len(left), len(right)]}
    return None


def verify_policy(policy: str, trials: dict, checkpoints: dict[str, str]) -> dict:
    first_clear, late_clear = WORLD_CLEAR_TICKS["early"], WORLD_CLEAR_TICKS["late"]
    early, late = (trials[name]["trace"] for name in ("early", "late"))
    repeat_difference = first_difference(early, trials["early_repeat"]["trace"])
    difference = first_difference(early, late)
    l_open, l_closed = early[first_clear], late[first_clear]
    positive = all((
        l_open["coordination"]["reopened_corridors"] == [list(EDGE)],
        l_closed["native_state_before_step"]["closed_corridors"] == [list(EDGE)],
        late[late_clear]["coordination"]["reopened_corridors"] == [list(EDGE)],
        l_open["decision"] is not None and l_closed["decision"] is not None,
    ))
    clearance_delta = None
    if positive:
        ps, ns = (r["decision"]["snapshot"] for r in (l_open, l_closed))
        key, rev = "->".join(EDGE), "->".join(reversed(EDGE))
        open_edges = (ps["execution_feedback"] or {}).get("corridor_updates", {})
        closed_edges = (ns["execution_feedback"] or {}).get("corridor_updates", {})
        positive = (
            key not in open_edges and rev not in open_edges and key in closed_edges and rev in closed_edges
            and l_open["decision"]["snapshot_digest"] != l_closed["decision"]["snapshot_digest"]
            and l_open["movement_observation"] == l_closed["movement_observation"]
        )
        left, right = (r["decision"]["raw_proposal"] for r in (l_open, l_closed))
        clearance_delta = {
            "changed_action_payload_fields": sorted(k for k in left if k.startswith("proposed_") and left[k] != right[k]),
            "owner_acceptance_early_late": [r["owner_transaction"]["receipt"]["accepted"] for r in (l_open, l_closed)],
            "visible_estimated_clear_at_late": closed_edges[key]["blocked_until_step"] if key in closed_edges else None,
        }
    prefix = early[:first_clear]
    decisions = [r for r in prefix if r["decision"] is not None]
    active = [r for r in decisions if (r["decision"]["active_pdg_context"] or {}).get("pdg_alert")]
    branch_key = {"V20_NAJS": "pdg_risk_mode", "V20_1_NAJS": "pdg2_mode"}.get(policy)
    exercised = [r["tick"] for r in active if r["decision"]["raw_proposal"]["telemetry"].get(branch_key)]
    refs = [r["tick"] for r in active if r["decision"]["sim_ref_state"] is not None]
    pdg_covered = not branch_key or bool(exercised) and (policy != "V20_1_NAJS" or exercised == refs)
    native_move_ticks = {}
    for world, trial in trials.items():
        clear_at = WORLD_CLEAR_TICKS[world]
        corridor_changes = [(r["step"], r["action"]) for r in trial["native_corridor_transactions"]]
        require(corridor_changes == [(0, "stop_then_replan"), (clear_at, "corridor_reopened")],
                f"unexpected actual corridor transitions: {policy}/{world}")
        native_move_ticks[world] = [r["tick"] for r in trial["trace"] for cmd in r["issued_commands"]
                                    if tuple(sorted(cmd["nodes"])) == EDGE]
        require(len(native_move_ticks[world]) == 1 and native_move_ticks[world][0] >= clear_at,
                f"missing or unauthorized crossing: {policy}/{world}")
        for r in trial["trace"]:
            if policy in CHECKPOINTS and r["decision"] is not None:
                tele = r["decision"]["raw_proposal"]["telemetry"]
                require(tele.get("checkpoint_sha256") == checkpoints[CHECKPOINTS[policy]]
                        and tele.get("inference_backend") == "numpy", f"checkpoint/backend mismatch: {policy}")
    prefix_closed = all(r["native_state_before_step"]["closed_corridors"] == [list(EDGE)] for r in prefix)
    prefix_match = len(prefix) == first_clear and early[:first_clear] == late[:first_clear]
    repeat_equal = trials["early"] == trials["early_repeat"]
    return {"pass": bool(prefix_closed and prefix_match and decisions and positive and repeat_equal and pdg_covered),
            "prefix_closed": prefix_closed, "prefix_match": prefix_match, "positive_control": positive,
            "repeat_equal": repeat_equal, "repeat_first_difference": repeat_difference, "first_world_difference": difference,
            "clearance_delta": clearance_delta, "native_closed_edge_move_ticks": native_move_ticks,
            "prefix_proposals": len(decisions),
            "prefix_accepted_receipts": sum(r["owner_transaction"]["receipt"]["accepted"] for r in decisions),
            "active_pdg_proposal_ticks": [r["tick"] for r in active], "pdg_recovery_branch_ticks": exercised,
            "actual_sim_reference_ticks": refs, "required_pdg_branch_covered": bool(pdg_covered)}


def run() -> dict:
    locked = json.loads((ROOT / F7_LOCK).read_text(encoding="utf-8"))["sha256_files"]
    require({name: digest(ROOT / name) for name in locked} == locked, "F7 lock differs before probe")
    checkpoints = checkpoint_digests()
    policies = {}
    for policy in POLICIES:
        trials = {}
        for world, tick in WORLD_CLEAR_TICKS.items():
            with virtual_clock_scope(poll_ms=.002):
                trials[world] = scenario(policy, tick)
        info = verify_policy(policy, trials, checkpoints)
        print(policy, info, flush=True)
        policies[policy] = {"checks": info, "worlds": trials}
    require(checkpoints == checkpoint_digests() and {name: digest(ROOT / name) for name in locked} == locked,
            "a frozen input changed in the course of the probe")
    source_files = {Path(__file__).resolve(), ROOT / F7_LOCK}
    for name, module in list(sys.modules.items()):
        file_name = getattr(module, "__file__", None)
        if name.startswith("amr_sched") and file_name:
            source_files.add(Path(file_name).resolve())
    return {"schema": "amr.goal-transfer-causal-feedback-dev.v1", "seed": SEED,
            "fixture": {"world_true_clear_ticks": WORLD_CLEAR_TICKS, "comparison_prefix_end_exclusive": 64,
                        "closed_edge": EDGE, "topology": POSES, "coordinator_epoch": EPOCH,
                        "budget_ms": BUDGET, "virtual_work_poll_ms": .002, "path_backend": "python_astar"},
            "runtime": {"python": sys.version.split()[0], "numpy": version("numpy"), "ortools": version("ortools")},
            "f7_lock_matched_before_and_after": locked, "checkpoint_sha256_matched_before_and_after": checkpoints,
            "source_sha256": {p.relative_to(ROOT).as_posix(): digest(p) for p in sorted(source_files)},
            "checks_pass": all(row["checks"]["pass"] for row in policies.values()), "policies": policies}


def render(result: dict) -> str:
    state = "PASS" if result["checks_pass"] else "FAIL"
    lines = ["# Frozen-policy causal feedback diagnostic (development SIL)", "",
             f"**{state} — paired current-closure observability.** The same corridor is physically closed in the scheduler "
             "from tick 0 through 63 in all worlds. The early world reopens at 64; the late world reopens at 80; "
             "a third world repeats early. Future truth is held by the episode driver, not stored on the simulator, "
             "network, corridor report, or policy. Each turn sends only the current observation. The frozen coordinator "
             "builds the visible clear-horizon estimate itself from its belief model.", "",
             "| Frozen arm | Shared-prefix proposals | Accepted receipts | First world difference | Frozen PDG recovery proposal ticks | Same live simulator passed |",
             "|---|---:|---:|---:|---|---:|"]
    for policy, record in result["policies"].items():
        row = record["checks"]
        diff = (row["first_world_difference"] or {}).get("tick", "—")
        active = ", ".join(map(str, row["pdg_recovery_branch_ticks"])) or "—"
        lines.append(f"| `{policy}` | {row['prefix_proposals']} | {row['prefix_accepted_receipts']} | {diff} | {active} | {len(row['actual_sim_reference_ticks'])} |")
    lines += ["", "The positive control compares both actual proposer snapshots at tick 64 under the same movement "
              "observation: the early arm no longer sees either directed corridor update, the late arm still does, "
              "and their snapshot digests differ. Below, changed action fields exclude a new input or candidate digest "
              "on its own. Transport and production outcomes come from native execution receipts and the kit tracker, "
              "not from proposal predictions. They test the clearance intervention, not a between-policy effect.", "",
              "| Frozen arm | Changed raw action fields at 64 | Estimated clear at 64 (late) | Actual issued crossing (early / late) | Transport done | Operation done |",
              "|---|---|---:|---:|---:|---:|"]
    for policy, record in result["policies"].items():
        row = record["checks"]
        delta = row["clearance_delta"] or {}
        fields = ", ".join(f"`{key}`" for key in delta.get("changed_action_payload_fields", [])) or "—"
        estimate = delta.get("visible_estimated_clear_at_late", "—")
        early, late = (record["worlds"][world] for world in ("early", "late"))
        move = row["native_closed_edge_move_ticks"]
        lines.append(f"| `{policy}` | {fields} | {estimate} | {move['early'][0]} / {move['late'][0]} | "
                     f"{early['task_done']} / {late['task_done']} | {early['operation_done']} / {late['operation_done']} |")
    lines += ["",
              "## Coverage and limits", "",
              "- Unmodified `PhysicalCVCRCoordinator` → registered frozen proposer → native transaction owner. The "
              "observer delegates every proposer attribute unchanged and never replaces a policy argument. It records the "
              "actual snapshot, full active PDG context, raw candidate, owner-validated candidate, and digest-linked receipt. "
              "Snapshot `now_monotonic` and physical wall timings are host diagnostics, excluded from the equality key; "
              "the actual snapshot retains that field and telemetry compares only the declared decision/provenance keys.",
              "- This fixture tests the physical API, where V20.1 receives the same live simulator under an alert, but its "
              "non-physical live-repair helper is gated off by `sim.executions`. The fixture does not validate that helper "
              "or establish that other simulator states are causal. No closure schedule is loaded into a perturbation model; "
              "a caller that supplies privileged future information is a different interface condition.",
              "- The single known operation uses one released kit. No separate unseen kit/operation-definition counterfactual "
              "is claimed. Operations are not filtered like unreleased tasks by the snapshot API, so known operation "
              "definitions must not be conflated with unknown future orders.",
              "- Matched one-robot line fixture (S–J–G), fixed seed, deterministic virtual CVCR work clock and Python A*. "
              "Scripted route/pose receipts exercise only software, not sensor fidelity, hardware safety, or deployment. "
              "No training, sealed inputs, Gazebo, ROS hardware, or policy/weight edits.", "",
              f"The JSON records SHA-256 values for {len(result['source_sha256'])} local dependency files and "
              f"{len(result['checkpoint_sha256_matched_before_and_after'])} checkpoint files. All F7 lock and non-stage2 "
              "checkpoint hashes matched before and after.", "",
              "```powershell", "python -m experiments.stage2_coordination.goal_transfer_causal_feedback", "```", ""]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--out-prefix", type=Path)
    mode.add_argument("--verify-against", type=Path, help="rerun and compare exact canonical evidence against existing JSON")
    mode.add_argument("--verify-only", action="store_true", help="run the checks without writing evidence")
    args = parser.parse_args()
    prefix = args.out_prefix or OUT
    json_path, md_path = prefix.with_suffix(".json"), prefix.with_suffix(".md")
    if not (args.verify_only or args.verify_against) and (json_path.exists() or md_path.exists()):
        parser.error("choose a new output prefix or use --verify-against")
    result = run()
    if args.verify_against:
        previous = json.loads(args.verify_against.read_text(encoding="utf-8"))
        require(canonical(result) == canonical(previous), "recomputed evidence differs from previous run")
        print("Exact canonical evidence reproduced", flush=True)
    elif not args.verify_only:
        md_path.write_text(render(result), encoding="utf-8")
        json_path.write_text(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    require(result["checks_pass"], "one or more causal observability checks did not pass")


if __name__ == "__main__":
    main()
