"""Deterministic development SIL witnesses for receipt, guide and native route ownership."""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from amr_sched.allocation.greedy import GreedyAllocator
from amr_sched.baselines.policy_registry import build_external_proposer
from amr_sched.cvcr.auditor import IndependentAuditor
from amr_sched.cvcr.physical_bridge import CorridorObstacleReport, PhysicalCVCRCoordinator
from amr_sched.cvcr.policy import CandidateProposal
from amr_sched.cvcr.snapshot import OperationSnapshot
from amr_sched.entities import Agv, Task, TaskStatus
from amr_sched.external_execution import ExternalExecution
from amr_sched.network import Network, Node
from amr_sched.planners import rust_spacetime_astar as native
from amr_sched.reservation import ReservationTable
from amr_sched.simulation import ReschedulePolicy, SimulationConfig, Simulator
from experiments.stage2_coordination.wp4_track_b_cross_fidelity import snapshot_frozen_track_b_weights

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "results/project_acceptance/goal_transfer_guide_chain_01"
SEED = 43117
ROBOT = "R"
BLOCK = ("A", "J")
FROZEN = ("rule_v10", "V19_ADAPTIVE_RL", "V20_NAJS", "V20_1_NAJS")


def require(condition: bool, description: str) -> None:
    if not condition:
        raise RuntimeError(description)


def fixture_net(case: str) -> Network:
    net = Network()
    for name, x, y in (("S", -1, 0), ("J", 0, 0), ("A", 2, 0), ("B", 2, 1), ("C", 2, -1), ("G", 4, 0)):
        net.add_node(Node(name, x, y))
    a_len = 2.24 if case == "M1" else 2.0
    for u, v, length in (("S", "J", 1.0), ("J", "A", a_len), ("A", "G", a_len),
                         ("J", "B", 2.24), ("B", "G", 2.24), ("J", "C", 2.24), ("C", "G", 2.24)):
        net.add_bidirectional(u, v, length)
    return net


class TracePlanner(native.RustSpaceTimeAStarPlanner):
    def __init__(self, stage: "Episode") -> None:
        super().__init__(dt=1.0, max_speed=1.0, use_sipp=True)
        self.stage = stage

    @staticmethod
    def create_reservation_table() -> ReservationTable:
        # Native SIPP converts the Python table for search. The coordinator's
        # recovery transaction deep-copies the owner table before committing.
        return ReservationTable()

    def plan(self, **kwargs: Any) -> Any:
        start, goal = kwargs["start"], kwargs["goal"]
        path = super().plan(**kwargs)
        stage = self.stage
        request_id = f"P{1 + sum(e['event'] == 'plan' for e in stage.trace)}"
        guide = list(stage.sim._guide_corridors.get(kwargs["agv_id"], []))
        record = stage.emit(
            "plan", request_id=request_id, start=start, goal=goal, planner_start_step=kwargs["start_step"],
            applied_guide_signature=self._applied_guide_sig, guide=guide,
            guide_receipt_id=stage.guide_receipt_id if guide else None,
            route=None if path is None else [start, *path.nodes],
            planned_arrivals=None if path is None else path.arrival_steps,
            blocked=list(sorted(stage.sim._closed_corridors)),
            transit=stage.sim._transit.get(ROBOT), node=stage.agv.cur_node,
            retained_pins=stage.pins(), custody=stage.task.assigned_agv, task_status=stage.task.status.value,
            gate_state=stage.gate.state, gate_stopped=stage.gate.stopped,
        )
        stage.last_plan = record
        return path


class Episode:
    def __init__(self, case: str, arm: str) -> None:
        self.case, self.arm = case, arm
        self.run_id = f"guide-dev-{case}-{arm}"
        self.net = fixture_net(case)
        self.agv = Agv(ROBOT, max_speed=1.0, start_node="S", load_time=2.0, unload_time=2.0)
        self.task = Task("T", pickup="S", dropoff="G", release_step=0, due_step=40)
        self.ops = [OperationSnapshot("OP", ("T",), "G", crew_id=1, tool_id=1, proc_steps=3, due_step=45)]
        self.gate = ExternalExecution(self.run_id, ROBOT, (-1, 0), source="isolated-sil-script",
                                      timeout=10.0, run_id=self.run_id, namespace_routes=True)
        self.trace: list[dict] = []
        self.last_plan: dict | None = None
        self.guide_receipt_id: str | None = None
        self.action_request: dict[str, str | None] = {}
        self.blocked = False
        self.active_probe: str | None = None
        self.frozen = build_external_proposer(arm, seed=SEED, use_rust=True, backend="numpy") if arm in FROZEN else None
        self.planner = TracePlanner(self)
        self.sim = Simulator(self.net, [self.task], [self.agv], self.planner, GreedyAllocator(),
                             SimulationConfig(dt=1.0, max_steps=70, planning_horizon=65,
                                              load_time=2.0, unload_time=2.0, record_trajectory=True,
                                              reservation_window=0, idle_retreat=False, deadlock_timeout=0,
                                              reschedule_policy=ReschedulePolicy.NONE), execution=self.gate)
        self.sim.reset()
        self.task, self.agv = self.sim.tasks[0], self.sim.agvs[0]

        class Proposer:
            def __call__(_, *a: Any, **kw: Any) -> CandidateProposal:
                return self.propose(*a, **kw)

            def __getattr__(_, key: str) -> Any:
                return getattr(self.frozen, key)

        self.coord = PhysicalCVCRCoordinator(self.sim, self.ops,
                                             policy_method=arm if self.frozen else "fixture_probe",
                                             seed=SEED, budget_ms=35.0, epoch_interval=12, use_rust=True,
                                             external_proposer=Proposer(), enable_belief_estimation=True)
        native_commit = self.coord.owner.validate_and_commit

        def commit(prop: CandidateProposal, **kw: Any) -> Any:
            before_job = self.job_tail()
            before_pins = self.pins()
            before_transit = self.sim._transit.get(ROBOT)
            before_command = None if self.gate.command is None else self.gate.command["route_id"]
            receipt = native_commit(prop, **kw)
            if receipt.accepted and prop.proposed_guide_routes is not None:
                self.guide_receipt_id = receipt.receipt_digest
            self.emit("receipt", receipt=asdict(receipt), guide=self.sim._guide_corridors,
                      proposed_guide_routes=prop.proposed_guide_routes, tail_before=before_job,
                      tail_after=self.job_tail(), pins_before=before_pins, pins_after=self.pins(),
                      transit_before=before_transit, transit_after=self.sim._transit.get(ROBOT),
                      action_before=before_command, action_after=None if self.gate.command is None else self.gate.command["route_id"],
                      custody=self.task.assigned_agv, task_status=self.task.status.value)
            return receipt

        self.coord.owner.validate_and_commit = commit

    def emit(self, event: str, **values: Any) -> dict:
        # Snapshot mutable maps now, and use materialized JSON value types throughout.
        e = json.loads(json.dumps(dict(index=len(self.trace), tick=self.sim._step_cursor, event=event, **values)))
        self.trace.append(e)
        return e

    def pins(self) -> dict:
        pins = self.sim._res.pins()
        return {"nodes": pins["nodes"], "edges": {k if isinstance(k, str) else "->".join(k): v for k, v in pins["edges"].items()}}

    def job_tail(self) -> list[str] | None:
        job = self.sim._jobs.get(ROBOT)
        return None if job is None else [h.dst for h in job.hops[job.idx:]]

    def propose(self, snapshot: Any, network: Any, *, budget_ms: float) -> CandidateProposal:
        snap_id = snapshot.compute_digest()
        if self.frozen is not None:
            raw = self.frozen(snapshot, network, budget_ms=budget_ms)
            require(raw.policy_id == self.arm and raw.snapshot_digest == snap_id, "frozen proposer identity changed")
            if self.arm != "rule_v10":
                require(raw.telemetry.get("inference_backend") == "numpy" and raw.telemetry.get("checkpoint_sha256"),
                        "unexpected frozen arm backend or checkpoint")
        else:
            probe = self.active_probe
            # Candidate route payload is identical for every active controlled probe.
            paths = {ROBOT: [("J", snapshot.tick), ("C", snapshot.tick + 3), ("G", snapshot.tick + 6)]} if probe else {}
            guide = {ROBOT: [("J", probe), (probe, "G")]} if probe in {"A", "B", "C"} else None
            key = hashlib.sha256(json.dumps([self.run_id, len(self.trace), snap_id, paths, guide], sort_keys=True).encode()).hexdigest()
            raw = CandidateProposal("amr-lgcvcr.candidate-proposal.v1", "fixture_probe", snap_id,
                                    [], [], [], {}, paths, {}, {}, 0.0, 0, key, {}, proposed_guide_routes=guide)
        fb = snapshot.execution_feedback
        self.emit("proposal", candidate_id=raw.candidate_digest, snapshot_id=snap_id, policy=raw.policy_id,
                  checkpoint=raw.telemetry.get("checkpoint_sha256"), guide=raw.proposed_guide_routes,
                  proposed_routes=raw.proposed_routes, probe=self.active_probe,
                  feedback_corridors=[] if fb is None else sorted(fb.corridor_updates),
                  robot_node=self.agv.cur_node, transit=self.sim._transit.get(ROBOT),
                  task_status=self.task.status.value, custody=self.task.assigned_agv)
        return raw

    def feedback(self, event: str, xy: list[float] | tuple[float, float], now: float,
                 *, action_override: str | None = None) -> dict:
        payload = {**self.gate.envelope(), "event": event, "pose": [*xy, 0.0],
                   "timestamp": now, "seq": self.gate.last_seq + 1}
        if action_override is not None:
            payload["route_id"] = action_override
        answer = self.sim.execution_feedback(payload, now)
        self.emit("execution_feedback", kind=event, route_id=payload["route_id"], task_id=payload["task_id"],
                  seq=payload["seq"], receipt_time=now, pose=payload["pose"], answer=answer,
                  request_id=self.action_request.get(payload["route_id"]))
        require(answer["accepted"] == (action_override is None), f"unexpected execution receipt: {payload}: {answer}")
        return answer

    def coordinate(self, now: float, *, probe: str | None = None, force: bool = False) -> Any:
        self.active_probe = probe
        report = self.coord.step_coordination(now, blocked_corridors=[CorridorObstacleReport(BLOCK)] if self.blocked else [],
                                              force_replan=force)
        self.active_probe = None
        if report.closed_corridors or report.replanned_detours:
            self.emit("coordination", closed=report.closed_corridors, replanned=report.replanned_detours,
                      feedback_signature=report.feedback_signature, reason=report.trigger_reason,
                      tail_after=self.job_tail(), pins=self.pins(), request=self.last_plan,
                      native_events=self.sim._deviation_log)
        return report

    def drain(self) -> list[dict]:
        commands = self.gate.drain_commands()
        for command in commands:
            action_id = command["route_id"]
            if command["kind"] == "MOVE":
                request_id = (self.action_request.get(command["resumes_route_id"]) if "resumes_route_id" in command
                              else self.last_plan["request_id"] if self.last_plan else None)
                self.action_request[action_id] = request_id
            job = self.sim._jobs.get(ROBOT)
            self.emit("command", command=command, request_id=self.action_request.get(action_id),
                      installed_job_tail=self.job_tail(), installed_job_hops=None if job is None else [asdict(h) for h in job.hops],
                      job_reserved_upto=None if job is None else job.reserved_upto,
                      pins=self.pins(), custody=self.task.assigned_agv,
                      task_status=self.task.status.value, transit=self.sim._transit.get(ROBOT))
        return commands

    def step(self) -> None:
        before = (self.task.status, self.task.assigned_agv, self.agv.cur_node, self.agv.state)
        self.sim.step_once()
        after = (self.task.status, self.task.assigned_agv, self.agv.cur_node, self.agv.state)
        if before != after:
            self.emit("scheduler_state", status=self.task.status.value, owner=self.task.assigned_agv,
                      node=self.agv.cur_node, agv_state=self.agv.state.value,
                      pickup_step=self.task.pickup_step, complete_step=self.task.complete_step,
                      old_status=before[0].value, old_owner=before[1], old_node=before[2], old_agv_state=before[3].value)

    def run(self) -> dict:
        self.feedback("POSE", self.gate.start_xy, 0.0)
        first = self.arm.removeprefix("early_") if self.arm.startswith("early_") else None
        self.coordinate(0.0, probe=first, force=True)
        handled_first = False
        handled_repair = False
        pending_move = None
        for i in range(1, 54):
            now = float(i)
            commands = self.drain()
            moves = [c for c in commands if c["kind"] == "MOVE"]
            require(not moves or (len(moves) == 1 and pending_move is None), "overlapping movement commands")
            if moves:
                pending_move = moves[0]
            if pending_move is not None and (not handled_first or self.sim._step_cursor >= self.sim._transit[ROBOT][3]):
                cmd, pending_move = pending_move, None
                if not handled_first:
                    handled_first = True
                    require(cmd["nodes"] == ["S", "J"] and self.task.status is TaskStatus.PICKED, "initial hop or custody mismatch")
                    if self.arm == "late_C":
                        self.feedback("POSE", [-0.5, 0], now)
                        self.coordinate(now, probe="C", force=True)
                        self.feedback("ARRIVED", cmd["target_xy"], now + 0.25)
                    elif self.case == "M2":
                        require(self.job_tail() == ["A", "G"], "M2 disturbance would miss the retained route")
                        self.feedback("POSE", [-0.5, 0], now)
                        self.blocked = True
                        pins_before = self.pins()
                        self.coordinate(now, force=True)
                        require(self.gate.fault and self.pins() == pins_before and self.task.assigned_agv == ROBOT,
                                "closure lost fault, pins or custody")
                        commands = self.drain()
                        require([c["kind"] for c in commands] == ["CANCEL"], "expected one stop command")
                        self.feedback("STOPPED", [-0.5, 0], now + 0.25)
                        denied = self.sim.replan_execution(cmd["route_id"], now + 0.25, robot_id=ROBOT)
                        require(not denied["accepted"] and self.pins() == pins_before, "mid-edge plan accepted or pins changed")
                        self.emit("ineligible_replan", route_id=cmd["route_id"], outcome=denied, pins=self.pins())
                        self.coordinate(now + 0.25)
                        resumed = self.drain()
                        require(len(resumed) == 1 and resumed[0].get("resumes_route_id") == cmd["route_id"], "retained hop not resumed")
                        self.feedback("ARRIVED", cmd["target_xy"], now + 0.5, action_override=cmd["route_id"])
                        self.feedback("ARRIVED", resumed[0]["target_xy"], now + 0.5)
                    else:
                        self.feedback("ARRIVED", cmd["target_xy"], now)
                else:
                    self.feedback("ARRIVED", cmd["target_xy"], now)
            if self.case == "M2" and self.blocked and not handled_repair and self.agv.cur_node == "J":
                require(self.gate.fault and self.gate.command is None and ROBOT not in self.sim._transit, "node recovery not gated")
                self.drain()
                self.feedback("STOPPED", [0, 0], now)
                probe = self.arm.removeprefix("repair_") if self.arm.startswith("repair_") else None
                rep = self.coordinate(now, probe=probe, force=True)
                require(tuple(rep.replanned_detours) == (ROBOT,), "native detour did not install")
                handled_repair = True
            self.step()
            self.coord.tracker.step(self.sim._step_cursor)
            if self.task.status is TaskStatus.COMPLETED:
                # Transport scheduler stops at all-done. Advance only the
                # production tracker on the same tick scale until its job ends.
                for production_tick in range(self.sim._step_cursor, self.sim.config.max_steps):
                    self.coord.tracker.step(production_tick)
                    if self.coord.tracker.all_done(production_tick):
                        self.emit("production", operation=asdict(self.ops[0]), transport_complete=self.task.complete_step,
                                  production_clock_tick=production_tick)
                        break
                break
        audit = IndependentAuditor.audit_simulation_run(self.sim, self.ops, require_trajectory=True)
        require(self.task.status is TaskStatus.COMPLETED and self.trace[-1]["event"] == "production" and audit.pass_audit,
                f"{self.case}/{self.arm} failed to complete or audit: {audit.issues}")
        return dict(case=self.case, arm=self.arm, trace=self.trace, audit=asdict(audit),
                    task_complete=self.task.complete_step, production_complete=self.ops[0].end_step)


CELLS = {
    "M1": ("early_route_only", "early_C", "late_C", *FROZEN),
    "M2": ("repair_route_only", "repair_C", "repair_A", *FROZEN),
}


def events(row: dict, name: str) -> list[dict]:
    return [event for event in row["trace"] if event["event"] == name]


def verify_row(row: dict) -> dict:
    plans = events(row, "plan")
    receipts = events(row, "receipt")
    proposals = {p["candidate_id"]: p for p in events(row, "proposal")}
    exec_feedback = events(row, "execution_feedback")
    arrivals = {e["route_id"]: e for e in exec_feedback if e["kind"] == "ARRIVED" and e["answer"]["accepted"]}
    commands = [e for e in events(row, "command") if e["command"]["kind"] == "MOVE"]
    command_ids = {e["command"]["route_id"] for e in commands}
    require(len(command_ids) == len(commands), "nonunique native action identity")
    require(row["audit"]["pass_audit"] and plans, "missing audit or plan")
    for r in receipts:
        native_receipt = r["receipt"]
        parent = proposals[native_receipt["candidate_digest"]]
        require(parent["index"] < r["index"] and parent["snapshot_id"] == native_receipt["snapshot_digest"],
                "unlinked scheduler receipt")
        require(not native_receipt["physical_authorization"], "SIL receipt authorized physical motion")
    for p in plans:
        receipt_id = p["guide_receipt_id"]
        if receipt_id is not None:
            prior = [r for r in receipts if r["receipt"]["receipt_digest"] == receipt_id and r["index"] < p["index"]]
            require(prior and prior[-1]["receipt"]["accepted"] and prior[-1]["guide"][ROBOT] == p["guide"],
                    "planner guide does not trace to successful receipt")
        cs = [e for e in commands if e["request_id"] == p["request_id"] and e["command"]["route_id"] in arrivals]
        route = p["route"]
        expected_edges = list(zip(route, route[1:]))
        installed_and_executed = [tuple(e["command"]["nodes"]) for e in cs]
        # P1 in M2 is deliberately superseded after the retained first edge.
        require(installed_and_executed == (expected_edges[:1] if row["case"] == "M2" and p is plans[0] else expected_edges),
                f"planner result differs from receipt-confirmed actions: {row['case']}/{row['arm']}")
        for command in cs:
            cmd = command["command"]
            src, dst = cmd["nodes"]
            arr = arrivals[cmd["route_id"]]
            require((src, dst) in {(h["src"], h["dst"]) for h in command["installed_job_hops"]}
                    and ROBOT in command["pins"]["edges"][f"{src}->{dst}"]
                    and command["custody"] == ROBOT and command["task_status"] == "picked"
                    and p["index"] < command["index"] < arr["index"]
                    and arr["request_id"] == p["request_id"] and arr["task_id"] == cmd["task_id"] == "T",
                    "route, occupancy, action or arrival identity did not reconcile")
    delivered = events(row, "production")
    terminal = delivered[0]
    require(len(delivered) == 1 and row["task_complete"] == terminal["transport_complete"]
            < terminal["operation"]["start_step"] < row["production_complete"]
            == terminal["production_clock_tick"] and terminal["operation"]["kit_task_ids"] == ["T"],
            "missing causal production completion")
    require(any(arr["pose"] == [4, 0, 0] and arr["tick"] <= row["task_complete"] for arr in arrivals.values()),
            "dropoff service preceded an accepted arrival")
    if row["case"] == "M2":
        blocked = events(row, "coordination")[0]
        repair = events(row, "coordination")[-1]
        denied = events(row, "ineligible_replan")
        mismatch = [e for e in exec_feedback if e["kind"] == "ARRIVED" and not e["answer"]["accepted"]]
        require(len(plans) == 2 and blocked["closed"] == [list(BLOCK)] and repair["replanned"] == [ROBOT],
                "missing closure or native replan")
        require(len(denied) == len(mismatch) == 1 and not denied[0]["outcome"]["accepted"]
                and "actual node arrival required" in denied[0]["outcome"]["reason"]
                and denied[0]["route_id"] == mismatch[0]["route_id"]
                and denied[0]["pins"] == blocked["pins"] and mismatch[0]["answer"]["reason"] == "identity mismatch",
                "missing guard denial, pin preservation or stale action rejection")
        require(plans[-1]["node"] == "J" and plans[-1]["gate_stopped"] and plans[-1]["transit"] is None
                and plans[-1]["retained_pins"] == {"nodes": {"J": [ROBOT]}, "edges": {}}
                and plans[-1]["task_status"] == "picked" and plans[-1]["custody"] == ROBOT
                and repair["tail_after"] == plans[-1]["route"][1:], "unverified recovered tail install")
        require(all(tuple(sorted(e["command"]["nodes"])) != BLOCK for e in commands), "closed edge was issued")
    guide_receipts = [r for r in receipts if r["receipt"]["accepted"] and r["proposed_guide_routes"]]
    active_guide_receipts = {p["guide_receipt_id"] for p in plans if p["applied_guide_signature"]}
    return dict(case=row["case"], arm=row["arm"], route=plans[-1]["route"],
                plan_request_id=plans[-1]["request_id"], plan_tick=plans[-1]["tick"],
                accepted_guide_receipts=len(guide_receipts), linked_guide_plan_count=sum(bool(p["applied_guide_signature"]) for p in plans),
                unconsumed_guide_receipts=sum(r["receipt"]["receipt_digest"] not in active_guide_receipts for r in guide_receipts),
                execution_actions=len(arrivals), accepted_receipts=sum(r["receipt"]["accepted"] for r in receipts),
                task_complete=row["task_complete"], production_complete=row["production_complete"])


def verify_matrix(rows: list[dict]) -> list[dict]:
    summaries = [verify_row(row) for row in rows]
    by_cell = {(s["case"], s["arm"]): s for s in summaries}
    raw = {(r["case"], r["arm"]): r for r in rows}
    require(len(by_cell) == len(rows) == sum(map(len, CELLS.values())), "missing or duplicate fixture results")
    for case, prefix in [("M1", "early"), ("M2", "repair")]:
        ref, guide = by_cell[case, f"{prefix}_route_only"], by_cell[case, f"{prefix}_C"]
        ref_row, guide_row = raw[case, f"{prefix}_route_only"], raw[case, f"{prefix}_C"]
        ref_prop = next(e for e in events(ref_row, "proposal") if e["probe"])
        guide_prop = next(e for e in events(guide_row, "proposal") if e["probe"])
        require(ref_prop["proposed_routes"] == guide_prop["proposed_routes"] and ref_prop["guide"] is None,
                "control candidate route payload differs")
        require(any(r["receipt"]["candidate_digest"] == ref_prop["candidate_id"] and r["receipt"]["accepted"]
                    for r in events(ref_row, "receipt")), "route-only negative was not accepted")
        ref_plan, guide_plan = [events(r, "plan")[-1] for r in (ref_row, guide_row)]
        for key in ("start", "goal", "planner_start_step", "blocked", "transit", "node", "retained_pins", "custody", "task_status", "gate_state"):
            require(ref_plan[key] == guide_plan[key], f"unmatched planner input: {case}/{key}")
        require(guide["route"] != ref["route"] and guide["route"][-2:] == ["C", "G"]
                and guide["linked_guide_plan_count"] == 1 and ref["linked_guide_plan_count"] == 0,
                "route-only payload did not separate from causal guide")
    late = by_cell["M1", "late_C"]
    require(late["unconsumed_guide_receipts"] == 1 and late["linked_guide_plan_count"] == 0
            and late["route"] == by_cell["M1", "early_route_only"]["route"], "late guide was not an unused control")
    late_receipt = next(e for e in events(raw["M1", "late_C"], "receipt") if e["proposed_guide_routes"])
    require(late_receipt["tail_before"] == late_receipt["tail_after"] and late_receipt["pins_before"] == late_receipt["pins_after"]
            and late_receipt["transit_before"] == late_receipt["transit_after"] is not None
            and late_receipt["action_before"] == late_receipt["action_after"] is not None,
            "late guide altered in-flight commitments")
    require("A" not in by_cell["M2", "repair_A"]["route"], "closed route defeated native guard")
    return summaries


def render(payload: dict) -> str:
    summaries = payload["summaries"]
    cells = {(r["case"], r["arm"]): r for r in summaries}
    m1_ref, m1_c, m2_ref, m2_c = (cells[key] for key in (
        ("M1", "early_route_only"), ("M1", "early_C"), ("M2", "repair_route_only"), ("M2", "repair_C"),
    ))

    def route(r: dict) -> str:
        return " → ".join(r["route"])

    frozen = [r for r in summaries if r["arm"] in FROZEN]
    frozen_nonempty = sum(r["accepted_guide_receipts"] for r in frozen)
    baseline_routes = {"M1": m1_ref["route"], "M2": m2_ref["route"]}
    frozen_matches = sum(r["route"] == baseline_routes[r["case"]] for r in frozen)
    lines = [
        "# M1/M2 development SIL: from guide receipt to installed route and delivery", "",
        f"All {len(summaries)} isolated episodes reached delivery and production completion and passed the independent "
        "schedule audit. These are mechanism witnesses from one robot, one transport task and one kit-dependent operation. "
        "They do not estimate a policy effect size or deployment readiness.", "",
        f"- **M1, guide before legal planning:** The same accepted `proposed_routes` payload appears in both arms. "
        f"Only the guide changes: route-only used **{route(m1_ref)}**; adding the C guide caused **{route(m1_c)}**. "
        "A separate late C guide was accepted and saved during an existing in-flight hop, left the command/pins/tail unchanged, "
        "and no later planner call read it before delivery.",
        f"- **M2, active blocked corridor and recovery:** With A–J closed while the loaded robot was on S–J, the owner "
        "latched a stop and preserved the edge/node pins and cargo owner. A direct mid-edge replan was rejected. "
        "The same still-open hop was resumed under a new action version, an old-version arrival was rejected, and only a fresh "
        f"stopped observation at J enabled the tail replan. Under identical closure feedback, route-only used **{route(m2_ref)}**; "
        f"adding the legal C guide caused **{route(m2_c)}**. A guide pointing toward the closed transition did not authorize it.",
        f"- **Frozen arms:** Registered policy outputs were passed through without edits. The {len(frozen)} frozen-policy "
        f"episodes yielded {frozen_nonempty} accepted nonempty guide maps; {frozen_matches}/{len(frozen)} used the same route as "
        "the corresponding route-only control. The controlled changes above were produced by scripted proposals.", "",
        "## Episode outcomes", "",
        "`Accepted guide` counts accepted proposals with a nonempty guide map. `Linked plan` counts planner calls with a "
        "nonempty synchronized guide signature linked to a receipt. The signature alone does not prove that an edge was "
        "eligible or that a guide changed the route; the matched interventions establish route selection for the legal C guide. "
        "In M2 the table shows the replacement tail from J, after the common S–J hop.", "",
        "| Case | Arm | Installed and receipt-confirmed route | Plan # / tick | Accepted guide | Linked plan | Unused guide | Task done | Production done |",
        "|---|---|---|---|---:|---:|---:|---:|---:|",
    ]
    lines.extend(
        f"| {r['case']} | `{r['arm']}` | {route(r)} | {r['plan_request_id']} / {r['plan_tick']} | "
        f"{r['accepted_guide_receipts']} | {r['linked_guide_plan_count']} | {r['unconsumed_guide_receipts']} | "
        f"{r['task_complete']} | {r['production_complete']} |"
        for r in summaries
    )
    lines.extend([
        "", "## Trace contract and limits", "",
        "The JSON links candidate and snapshot digests to the native transaction receipt, then the stored guide to the next "
        "legal SIPP planner request. It reconciles planned directed edges with native job hops, scheduler pins, issued MOVE "
        "action IDs, matching ARRIVED receipts, custody and transport completion. In M2 it also retains the corridor revision, "
        "the reported route ID, the CANCEL, old/new action IDs, fresh stopped-node and the native reroute receipt.", "",
        f"The two fixtures use a common six-node shape, scheduler quantum 1 s, fixed development seed {SEED}, one worker, "
        "one tool, a two-tick load and unload, and a three-tick operation after delivery. Within each fixture the geometry, "
        "task/resource stream, proposal timing, start/due steps, solver, closure schedule and alternate costs match between "
        "route-only and C-guide controls. The clamps, pin ownership, task custody and native replan method are not replaced. "
        "Trace identities are deterministic episode-local namespaces; they do not imply a production action version.", "",
        "The execution gate receives deterministic SIL route/pose receipts; they are not measured trajectories. The fixture "
        "uses native Rust SIPP with a copyable Python `ReservationTable` as the owner store, converted to native reservation "
        "data for the search. A preflight attempt using the Rust-owned table exited during M2; this pilot neither diagnoses "
        "nor validates Rust-owned table recovery. WP4 used Python A*, which does not synchronize the soft guide map, so this "
        "pilot neither retroactively establishes consumption in WP4 nor measures changes against its outcomes. No Gazebo, "
        "ROS hardware, shield-stress test, training, or sealed data replay was used.", "",
        f"Checkpoint SHA-256 before/after matched across {len(payload['checkpoint_sha256_before'])} files. "
        "The JSON stores source and loaded planner-library hashes.", "",
        "```powershell", "python -m experiments.stage2_coordination.goal_transfer_guide_chain", "```", "",
    ])
    return "\n".join(lines)


def digest(file: Path) -> str:
    return hashlib.sha256(file.read_bytes()).hexdigest()


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--smoke", nargs=2, metavar=("CASE", "ARM"), help="validate one cell without publishing")
    cli.add_argument("--out-prefix", type=Path, default=OUT, help="write this prefix's .json and .md files")
    args = cli.parse_args()
    if args.smoke:
        case, arm = args.smoke
        require(case in CELLS and arm in CELLS[case], "unknown experiment cell")
        row = Episode(case, arm).run()
        print(json.dumps(verify_row(row)))
        return
    before = snapshot_frozen_track_b_weights()
    rows = [Episode(case, arm).run() for case, arms in CELLS.items() for arm in arms]
    summaries = verify_matrix(rows)
    after = snapshot_frozen_track_b_weights()
    require(before == after, "checkpoint changes detected")
    primary = {
        "V19_ADAPTIVE_RL": "amr_sched/checkpoints/v19/v19_hetero_rl.npz",
        "V20_NAJS": "amr_sched/checkpoints/v20/v20_critic_weights.npz",
        "V20_1_NAJS": "amr_sched/checkpoints/v20/v20_critic_weights.npz",
    }
    for row in rows:
        if row["arm"] in primary:
            found = {p["checkpoint"] for p in events(row, "proposal")}
            require(found == {before[primary[row["arm"]]]}, "unexpected primary frozen checkpoint provenance")
    native_path = Path(native._PLANNER_LIB_PATH)
    sources = [Path(__file__), Path(native.__file__), *(ROOT / "amr_sched" / p for p in (
        "simulation.py", "external_execution.py", "reservation.py", "cvcr/physical_bridge.py", "cvcr/transaction.py",
        "cvcr/production.py", "baselines/policy_registry.py", "rl/v19_hetero_constructor.py", "rl/v20_najs.py",
    ))]
    payload = {
        "schema": "amr.goal-transfer-guide-chain-dev.v1", "scope": "unsealed_scripted_sil", "seed": SEED,
        "checkpoint_sha256_before": before, "checkpoint_sha256_after": after,
        "source_sha256": {p.relative_to(ROOT).as_posix(): digest(p) for p in sources},
        "planner_library": {"basename": native_path.name, "sha256": digest(native_path)},
        "summaries": summaries, "rows": rows,
    }
    prefix = args.out_prefix
    prefix.parent.mkdir(parents=True, exist_ok=True)
    prefix.with_suffix(".json").write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    prefix.with_suffix(".md").write_text(render(payload), encoding="utf-8")
    print(f"Verified and wrote {len(rows)} impulse and observational trace witnesses to {prefix}")


if __name__ == "__main__":
    main()
