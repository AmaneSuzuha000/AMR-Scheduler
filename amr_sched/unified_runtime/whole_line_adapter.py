"""Drive the measured whole-line runtime with transport-neutral observations."""

from collections import deque
from collections.abc import Iterable, Mapping
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import asdict, dataclass
from math import isfinite
from threading import RLock
from typing import Any, Protocol

from tools.wheelset_scene.whole_line_runtime import FULL_STAGES, STORED_JOB, STORAGE_UNLOAD, WholeLineRuntime

from amr_sched.algorithms.adaptive_servo_dock import AdaptiveServoDock
from amr_sched.algorithms.headway_cbf import HeadwayCBF, ResourceState

from .custody import CustodyCheckpoint, CustodyError, CustodyStore
from .models import (
    AssignedUnit, HolderId, JobId, KittingMode, LineId, ObservationEnvelope,
    Receipt, ReceiptId, ReceiptStage, WorkpieceId, plain,
)


class ObservationTransport(Protocol):
    """Provide timestamped observations in transport arrival order."""

    def receive(self) -> ObservationEnvelope | None:
        """Return the next queued observation, or None when the stream is empty."""
        ...


class InMemoryObservationTransport:
    """Queue observation envelopes from in-process producers."""

    def __init__(self) -> None:
        """Start an empty FIFO observation stream."""
        self._queue: deque[ObservationEnvelope] = deque()

    def publish(self, observation: ObservationEnvelope) -> None:
        """Append a measured envelope to the stream."""
        self._queue.append(observation)

    def receive(self) -> ObservationEnvelope | None:
        """Take the oldest queued envelope, if available."""
        try:
            return self._queue.popleft()
        except IndexError:
            return None


class ReplayObservationTransport:
    """Play a recorded stream in its original arrival order."""

    def __init__(self, observations: Iterable[ObservationEnvelope]) -> None:
        """Open a replay over the supplied observation records."""
        self._observations = iter(observations)

    def receive(self) -> ObservationEnvelope | None:
        """Read the next recorded envelope, or None after the recording ends."""
        return next(self._observations, None)


@dataclass(frozen=True)
class WholeLineCheckpoint:
    """In-process snapshot of line execution, command identities, and custody."""

    runtime: dict[str, Any]
    supply: dict[str, Any]
    commands: dict[str, dict[str, Any]]
    workpieces: dict[str, WorkpieceId]
    attempts: dict[str, int]
    seen: frozenset[tuple[str, int]]
    revision: int
    time_s: float
    line_id: LineId
    custody: CustodyCheckpoint | None
    serial_mismatches: dict[WorkpieceId, str]


class WholeLineAdapter:
    """Bind each whole-line command to the job and revision that issued it.

    The adapter owns runtime mutations and serializes them with custody updates.
    The runtime owns station capacity and the measured finishing recipe.
    """

    def __init__(
        self,
        runtime: WholeLineRuntime,
        *,
        transport: ObservationTransport | None = None,
        custody: CustodyStore | None = None,
        line_id: LineId | None = None,
        simulate_devices: bool | None = None,
        headway: HeadwayCBF | None = None,
        docking: AdaptiveServoDock | None = None,
    ) -> None:
        """Attach a runtime, an optional observation source, and optional custody."""
        self.runtime = runtime
        self._headway = HeadwayCBF() if headway is None else headway
        self._docking = AdaptiveServoDock() if docking is None else docking
        self.transport = transport if transport is not None else InMemoryObservationTransport()
        self.simulate_devices = (isinstance(self.transport, InMemoryObservationTransport)
                                 if simulate_devices is None else simulate_devices)
        self.custody = custody
        self.line_id = line_id if line_id is not None else LineId(runtime.run_id)
        self.outfeed_holder = HolderId(f"{self.line_id}:outfeed")
        self._lock = RLock()
        self._commands: dict[str, dict[str, Any]] = {}
        self._workpieces: dict[str, WorkpieceId] = {}
        self._attempts: dict[str, int] = {}
        self._serial_mismatches: dict[WorkpieceId, str] = {}
        self._seen: set[tuple[str, int]] = set()
        self._revision = 0
        self._time_s = 0.0
        self._done_worker_cache: dict[str, tuple[Any, dict[str, Any], list[Any]]] = {}
        self._done_command_cache: dict[str, dict[str, Any]] = {}
        if custody is not None:
            checkpoint = custody.checkpoint()
            try:
                for holder in (*runtime.carrier_ids, *(bay for bays in runtime.bays.values() for bay in bays)):
                    custody.set_capacity(HolderId(holder), 1)
            except CustodyError:
                custody.restore(checkpoint)
                raise

    @property
    def state_revision(self) -> int:
        """Return the most recently issued command revision."""
        with self._lock:
            return self._revision

    @property
    def bay_occupants(self) -> dict[str, str]:
        """Map occupied bay IDs to their original job IDs."""
        with self._lock:
            return self.runtime.bay_occupants

    @property
    def bay_reservations(self) -> dict[str, str]:
        """Map incoming bay reservations to the jobs holding them."""
        with self._lock:
            return dict(self.runtime.bay_reservations)

    @property
    def carrier_occupants(self) -> dict[str, str]:
        """Map carriers committed to active transfers to their original job IDs."""
        with self._lock:
            return {carrier: self.runtime.commands[token]["job"]
                    for carrier, token in self.runtime.carrier_commands.items()}

    def admit(
        self,
        job_id: JobId,
        now: float,
        *,
        observation: Mapping[str, Any],
        workpiece_id: WorkpieceId | None = None,
        assigned_unit: AssignedUnit | None = None,
        expected_serial: str | None = None,
    ) -> bool:
        """Admit a stopped job with optional workpiece and unit custody identities."""
        workpiece = workpiece_id if workpiece_id is not None else WorkpieceId(job_id)
        with self._lock, self._custody_transaction():
            if workpiece in self._workpieces.values():
                return False
            accepted = self.runtime.admit(job_id, now, observation=observation)
            self._time_s = now
            if not accepted:
                return False
            if self.custody is not None:
                holder = HolderId(self.runtime.jobs[job_id]["bay_id"])
                registered = self.custody.get_workpiece(workpiece)
                if registered is None:
                    self.custody.register_workpiece(
                        workpiece, kitting_mode=(KittingMode.SERIAL_MATCHED if expected_serial
                                                 else KittingMode.INTERCHANGEABLE_POOL),
                        current_holder=holder, assigned_unit=assigned_unit, expected_serial=expected_serial,
                    )
                elif registered.current_holder != holder or (
                    assigned_unit is not None and registered.assigned_unit != assigned_unit
                ) or (expected_serial is not None and registered.expected_serial != expected_serial
                ):
                    raise CustodyError("Admitted workpiece must match its registered holder and unit")
                self.custody.record_receipt(Receipt(
                    self._receipt_id(job_id, 0, ReceiptStage.TASK_RELEASE), ReceiptStage.TASK_RELEASE,
                    None, job_id, self.line_id, workpiece, None, 0, now,
                ))
            self._workpieces[job_id] = workpiece
            return True

    def dispatch(self, now: float) -> list[dict[str, Any]]:
        """Issue eligible transfers and device operations with command revisions."""
        with self._lock:
            rt = self.runtime
            has_restock = (
                self.simulate_devices
                and rt.supply.active is None
                and any(qty == 0 for qty in rt.supply.stock.values())
            )
            has_expired = any(
                (cmd := rt.commands.get(tok)) is not None
                and cmd["status"] == "active"
                and now - cmd["issued_at"] >= rt.timeout
                for tok in rt.in_flight.values()
            )
            has_ready = any(
                st["state"] == "ready"
                and job not in rt.in_flight
                and ((rt.places[st["index"]].device and not st["device_done"]) or st["index"] + 1 < len(rt.places))
                for job, st in rt.jobs.items()
            )
            if not (has_restock or has_expired or has_ready or rt.pending):
                rt._time(now)
                self._time_s = now
                return []
            with self._custody_transaction():
                if self.simulate_devices:
                    supply = self.runtime.supply
                    with supply.lock:
                        for station, quantity in supply.stock.items():
                            if quantity == 0 and supply.active is None:
                                supply.stock[station] = supply.capacity
                                supply.event('SIMULATED_SUPPLY_RESTOCKED', now, station=station)
                self.runtime.expire(now)
                issued = self.runtime.dispatch(now, device_ready=self._device_ready if self.simulate_devices else None,
                                               transfer_ready=self._transfer_ready)
                self._time_s = now
                for command in issued:
                    self._tag(command)
                    if self.custody is not None and command["kind"] == "transfer":
                        self.custody.reserve(command["bay_id"], command["workpiece_id"])
                        self.custody.reserve(command["carrier_id"], command["workpiece_id"])
                        self._record_grant(command, now)
                return issued

    def _transfer_ready(self, job, carrier, bay, now):
        """Filter the exclusive simulated carrier slot and destination bay before issue."""
        resources = (
            ResourceState(carrier, self.runtime.carrier_commands.get(carrier)),
            ResourceState(bay, self.runtime.bay_occupants.get(bay) or self.runtime.bay_reservations.get(bay)),
        )
        return self._headway.allows(job, now, resources)

    def _device_ready(self, stage: str) -> bool:
        """Admit simulated storage gate operations up to the free slot count."""
        if stage != 'storage_wait':
            return True
        storage = self.runtime.storage
        active_waits = sum(
            1 for token in self.runtime.in_flight.values()
            if self.runtime.commands[token]['stage_id'] == stage
            and self.runtime.commands[token]['kind'] == 'device'
        )
        return storage.free_slots() > active_waits

    @staticmethod
    def _simulate_device(worker, token, now, pose) -> None:
        """Apply abstract device effects after pose validation and identify their source."""
        stage = worker.commands[token]['station']
        if stage == 'identification':
            if not worker.tag_read(token, f'DEMO-{worker.job}', now):
                raise RuntimeError('simulated tag read rejected')
        elif stage in {'opening', 'demount', 'closing', 'press'}:
            kind = 'cap' if stage in {'opening', 'closing'} else 'bearing'
            for name, part in worker.items.items():
                if part['kind'] != kind:
                    continue
                if stage in {'opening', 'demount'}:
                    worker.part_state[name] = 'binned'
                    worker.bins[part['bin']].append(name)
                else:
                    worker.bins[part['bin']].remove(name)
                    worker.part_state[name] = 'refitted' if stage == 'closing' else 'removed'
            if stage == 'press':
                worker.fitted_sides[:] = ['left', 'right']
                worker.component_state.update(dict.fromkeys(worker.components, 'fitted'))
        elif stage in {'run_in', 'painting'}:
            worker.finish_evidence[stage] = {'kind': 'SIMULATED_DEVICE_EFFECT'}
        elif stage == 'storage_wait':
            if not worker.storage.reserve(worker.job, token, now):
                raise RuntimeError('simulated storage reserve rejected')
        elif stage == 'storage':
            reserved_token = worker.storage.reserved_token_for(worker.job)
            if reserved_token is None or not worker.storage.committed(worker.job, reserved_token, now, pose):
                raise RuntimeError('simulated storage commit rejected')
        worker.event('SIMULATED_DEVICE_EFFECT', now, command_id=token, station=stage)

    def active_commands(self) -> tuple[dict[str, Any], ...]:
        """Return detached commands awaiting correlated observations."""
        with self._lock:
            return tuple(deepcopy(command) for command in self._commands.values())

    def begin_unload(self, now: float) -> dict[str, Any] | None:
        """Issue one measured unload command paired atomically to a ready storage slot."""
        with self._lock:
            token = self.runtime.begin_unload(now)
            self._time_s = now
            if token is None:
                existing = next((cmd for cmd in self._commands.values() if cmd["kind"] == "unload"), None)
                return deepcopy(existing) if existing is not None else None
            job = self.runtime.storage.occupant_for_token(token)
            if job is None:
                return None
            state = self.runtime.jobs.get(job, {})
            command = dict(id=token, job=job, kind="unload", stage_id=FULL_STAGES[-1]["id"],
                           carrier_id=state.get("carrier_id"), bay_id=state.get("bay_id"), issued_at=now)
            self._tag(command)
            return command

    def observe(self, observation: ObservationEnvelope, *, now: float | None = None) -> bool:
        """Apply a fresh observation only to the matching active command."""
        with self._lock:
            command = self._commands.get(observation.job_id)
            if command is None or observation.identity in self._seen:
                return False
            expected = (command["state_revision"], command["stage_id"], command["carrier_id"], command["bay_id"])
            actual = (observation.state_revision, observation.stage_id, observation.carrier_id, observation.bay_id)
            if actual != expected or any(measured is not None and measured != committed
                                         for measured, committed in (
                (observation.command_id, command["id"]), (observation.line_id, self.line_id),
                (observation.workpiece_id, command["workpiece_id"]), (observation.attempt, command["attempt"]),
            )):
                return False

            measurement = plain(observation.evidence)
            fields = dict(entity=observation.job_id, time_s=observation.sim_time_s, command_id=command["id"],
                          stage_id=command["stage_id"], carrier_id=command["carrier_id"], bay_id=command["bay_id"])
            if any(measurement.get(key, value) != value for key, value in fields.items()):
                return False
            measurement.update(fields)
            now = max(self._time_s, observation.sim_time_s) if now is None else now
            if not isfinite(now) or now < self._time_s:
                return False
            # A matching envelope consumes its stream cursor even when the evidence fails.
            self._seen.add(observation.identity)

            try:
                with self._custody_transaction():
                    if command['kind'] in {'transfer', 'unload'}:
                        active = self.runtime.commands.get(command['id'], command)
                        target = (STORAGE_UNLOAD if command['kind'] == 'unload' else
                                  next(place.target for place in self.runtime.places if place.id == active['target']))
                        dock = self._docking.evaluate(now_s=now, issued_at_s=active['issued_at'],
                                                      timeout_s=self.runtime.timeout, target=target,
                                                      evidence=measurement)
                        if command['id'] in self.runtime.commands:
                            active['docking'] = asdict(dock)
                        if dock.status != 'observed_complete':
                            if dock.status == 'failed':
                                self.runtime.expire(now)
                            self._time_s = now
                            return False

                    if command["kind"] == "unload":
                        accepted = self.runtime.complete_unload(command["id"], now, measurement)
                    else:
                        accepted = self.runtime.complete(
                            command["id"], now, measurement,
                            simulate_device=self._simulate_device if self.simulate_devices else None,
                        )
                    self._time_s = now
                    if not accepted:
                        return False
                    if self.custody is not None and observation.job_id != STORED_JOB:
                        self._commit_custody(command, observation)
                    del self._commands[observation.job_id]
                    return True
            except CustodyError:
                piece = self.custody.get_workpiece(command['workpiece_id']) if self.custody else None
                if piece and piece.expected_serial and observation.serial_no and piece.expected_serial != observation.serial_no:
                    self._serial_mismatches[piece.workpiece_id] = observation.serial_no
                return False

    def rejected_serial(self, workpiece_id):
        """Return the last mismatched serial for the committed diagnostics view."""
        with self._lock:
            return self._serial_mismatches.get(workpiece_id)

    def advance_time(self, now):
        """Latch feedback timeouts at the session frontier while retaining claims."""
        with self._lock:
            self.runtime.expire(now)
            self._time_s = now

    def retry(self, token, now, *, observations):
        """Require measured stops and screen a replacement before issuing a new grant."""
        with self._lock, self._custody_transaction():
            command = self.runtime.commands.get(token)
            if command is None or command['status'] != 'failed':
                return None
            if not self.runtime.confirm_stopped(token, now=now, observations=observations):
                return None
            self._time_s = now

            def retained_claim_ready(job, carrier, bay, time):
                """Check the stopped command still owns both claims."""
                states = (
                    ResourceState(carrier, reserved=self.runtime.carrier_commands.get(carrier) == token),
                    ResourceState(bay, occupant=self.runtime.bay_occupants.get(bay),
                                  reserved=self.runtime.bay_reservations.get(bay) == job),
                )
                return self._headway.allows(job, time, states)

            replacement = self.runtime.recover(token, now, transfer_ready=retained_claim_ready)
            if replacement is None:
                return None
            # The replacement is handed to this caller, so dispatch must not issue it again.
            issued = next(command for command in self.runtime.pending if command['id'] == replacement)
            self.runtime.pending.remove(issued)
            self._tag(issued)
            if self.custody is not None and issued['kind'] == 'transfer':
                self._record_grant(issued, now)
            return issued

    def poll(self, *, now: float | None = None) -> list[bool]:
        """Drain available envelopes and return the acceptance result for each one."""
        with self._lock:
            results = []
            while (observation := self.transport.receive()) is not None:
                results.append(self.observe(observation, now=now))
            return results

    def checkpoint(self) -> WholeLineCheckpoint:
        """Snapshot execution and deduplication state at a transport boundary."""
        supply = self.runtime.supply
        with self._lock, supply.lock:
            memo = {}
            rt_vars = {key: value for key, value in vars(self.runtime).items() if key != "supply"}
            rt_events = list(rt_vars.pop("events"))
            workers = rt_vars.pop("workers")
            storage = rt_vars.pop("storage")
            supply_vars = {key: value for key, value in vars(supply).items() if key != "lock"}
            sup_events = list(supply_vars.pop("events"))

            # Append-only event logs and terminal done/superseded records are immutable; deepcopy only active mutable objects.
            done_cache = self._done_worker_cache
            worker_snaps = {}
            jobs_state = rt_vars.get("jobs", {})
            for job_id, worker in workers.items():
                is_done = jobs_state.get(job_id, {}).get("state") == "complete"
                if is_done and job_id in done_cache:
                    cached = done_cache[job_id]
                    worker_snaps[job_id] = (cached[0], deepcopy(cached[1], memo), list(cached[2]))
                else:
                    w_vars = {k: v for k, v in vars(worker).items() if k not in ("events", "storage")}
                    snap = (type(worker), deepcopy(w_vars, memo), list(worker.events))
                    if is_done:
                        done_cache[job_id] = snap
                    worker_snaps[job_id] = snap
            storage_vars = {k: v for k, v in vars(storage).items() if k != "events"}
            storage_snap = (deepcopy(storage_vars, memo), list(storage.events))

            rt_commands_raw = rt_vars.pop("commands")
            cmd_cache = self._done_command_cache
            rt_commands_copy = {}
            for tok, cmd in rt_commands_raw.items():
                if cmd.get("status") in ("done", "superseded"):
                    cached = cmd_cache.get(tok)
                    if cached is None:
                        cached = deepcopy(cmd, memo)
                        cmd_cache[tok] = cached
                    rt_commands_copy[tok] = cached
                else:
                    cmd_cache.pop(tok, None)
                    rt_commands_copy[tok] = deepcopy(cmd, memo)

            sup_consumed = supply_vars.pop("consumed")
            sup_log = supply_vars.pop("log", None)
            runtime_copy, supply_copy, commands_copy = deepcopy((rt_vars, supply_vars, self._commands), memo)
            runtime_copy["commands"] = rt_commands_copy
            runtime_copy["events"] = rt_events
            runtime_copy["_worker_snaps"] = worker_snaps
            runtime_copy["_storage_snap"] = storage_snap
            supply_copy["consumed"] = set(sup_consumed)
            if sup_log is not None:
                supply_copy["log"] = list(sup_log)
            supply_copy["events"] = sup_events
            return WholeLineCheckpoint(
                runtime_copy, supply_copy, commands_copy, dict(self._workpieces), dict(self._attempts),
                frozenset(self._seen), self._revision, self._time_s, self.line_id,
                self.custody.checkpoint() if self.custody is not None else None, dict(self._serial_mismatches),
            )

    def restore(self, state: WholeLineCheckpoint) -> None:
        """Restore execution and custody while retaining the supply and transport owners."""
        supply = self.runtime.supply
        with self._lock, supply.lock:
            memo = {}
            if state.line_id != self.line_id or (state.custody is None) != (self.custody is None):
                raise ValueError("Checkpoint requires the same line and custody configuration")
            rt_copy = dict(state.runtime)
            rt_events = list(rt_copy.pop("events"))
            rt_commands_snap = rt_copy.pop("commands")
            worker_snaps = rt_copy.pop("_worker_snaps")
            storage_snap = rt_copy.pop("_storage_snap")
            sup_copy = dict(state.supply)
            sup_events = list(sup_copy.pop("events"))
            sup_consumed = set(sup_copy.pop("consumed"))
            sup_log = sup_copy.pop("log", None)

            runtime, supply_state, commands = deepcopy((rt_copy, sup_copy, state.commands), memo)
            runtime["commands"] = {tok: deepcopy(cmd, memo) for tok, cmd in rt_commands_snap.items()}
            runtime["events"] = rt_events
            supply_state["events"] = sup_events
            supply_state["consumed"] = sup_consumed
            if sup_log is not None:
                supply_state["log"] = list(sup_log)
            self._done_worker_cache.clear()
            self._done_command_cache.clear()
            orig_storage = self.runtime.storage
            st_vars, st_events = storage_snap
            vars(orig_storage).clear()
            vars(orig_storage).update(deepcopy(st_vars, memo), events=list(st_events))
            restored_workers = {}
            orig_workers = self.runtime.workers
            for job_id, (w_cls, w_vars, w_events) in worker_snaps.items():
                w_obj = orig_workers.get(job_id)
                if w_obj is None:
                    w_obj = w_cls.__new__(w_cls)
                vars(w_obj).clear()
                vars(w_obj).update(deepcopy(w_vars, memo), events=list(w_events), storage=orig_storage)
                restored_workers[job_id] = w_obj
            runtime["workers"] = restored_workers
            runtime["storage"] = orig_storage

            for key in vars(supply).keys() - supply_state.keys() - {"lock"}:
                del vars(supply)[key]
            vars(supply).update(supply_state)
            vars(self.runtime).clear()
            vars(self.runtime).update(runtime, supply=supply)
            self._commands = commands
            self._workpieces = dict(state.workpieces)
            self._attempts = dict(state.attempts)
            self._serial_mismatches = dict(state.serial_mismatches)
            self._seen = set(state.seen)
            self._revision = state.revision
            self._time_s = state.time_s
            if self.custody is not None:
                self.custody.restore(state.custody)

    @contextmanager
    def _custody_transaction(self):
        """Roll back coupled line and custody mutations if either raises."""
        checkpoint = self.checkpoint() if self.custody is not None else None
        try:
            yield
        except Exception:
            if checkpoint is not None:
                self.restore(checkpoint)
            raise

    def _tag(self, command: dict[str, Any]) -> None:
        """Assign a unique revision and publish the original job on a command."""
        self._revision += 1
        job = command["job"]
        if command['kind'] == 'transfer':
            self._attempts[job] = self._attempts.get(job, -1) + 1
        command.update(job_id=job, workpiece_id=self._workpieces.get(job, WorkpieceId(job)),
                       line_id=self.line_id, state_revision=self._revision,
                       attempt=self._attempts.get(job, 0))

        self._commands[job] = deepcopy(command)

    def _receipt_id(self, job: JobId, attempt: int, stage: ReceiptStage) -> ReceiptId:
        """Address a receipt within the line's job and route attempt."""
        return ReceiptId(f"{self.line_id}:{job}:{attempt}:{stage.value}")

    def _record_grant(self, command, now):
        """Publish the screened request, claim and motion grant at issue time."""
        job, workpiece, attempt = command['job_id'], command['workpiece_id'], command['attempt']
        parent = self._receipt_id(job, 0, ReceiptStage.TASK_RELEASE)
        for stage in (ReceiptStage.ROUTE_REQUEST, ReceiptStage.CLAIM, ReceiptStage.MOTION_GRANT):
            receipt = Receipt(self._receipt_id(job, attempt, stage), stage, parent, job, self.line_id,
                              workpiece, command['carrier_id'], attempt, now)
            self.custody.record_receipt(receipt)
            parent = receipt.id

    def _commit_custody(self, command: dict[str, Any], observation: ObservationEnvelope) -> None:
        """Record the observed holder transition using the existing custody lineage."""
        job, workpiece, attempt = command["job_id"], command["workpiece_id"], command["attempt"]
        if command["kind"] == "transfer":
            parent = self._receipt_id(job, attempt, ReceiptStage.MOTION_GRANT)
            if self.custody.get_workpiece(workpiece).current_holder != command["source_bay_id"]:
                raise CustodyError("Transfer source does not match the committed holder")
            for stage in (ReceiptStage.MOTION_RECEIPT, ReceiptStage.ROUTE_RECEIPT):
                receipt = Receipt(self._receipt_id(job, attempt, stage), stage, parent, job, self.line_id,
                                  workpiece, command["carrier_id"], attempt, observation.sim_time_s)
                if stage is ReceiptStage.MOTION_RECEIPT:
                    accepted = self.custody.record_receipt(
                        receipt, observation=observation, to_holder=command["bay_id"],
                        expected_revision=command["state_revision"],
                    )
                    if accepted.id != receipt.id:
                        raise CustodyError("Observation was already committed to another receipt")
                else:
                    self.custody.record_receipt(receipt)
                parent = receipt.id
            self.custody.release_reservation(command["carrier_id"], workpiece)
        elif command["kind"] == "unload":
            if self.custody.get_workpiece(workpiece).current_holder != command["bay_id"]:
                raise CustodyError("Unload bay does not match the committed holder")
            stage = ReceiptStage.DELIVERY_RECEIPT
            receipt = Receipt(self._receipt_id(job, attempt, stage), stage,
                              self._receipt_id(job, attempt, ReceiptStage.ROUTE_RECEIPT), job, self.line_id,
                              workpiece, command["carrier_id"], attempt, observation.sim_time_s)
            accepted = self.custody.record_receipt(
                receipt, observation=observation, to_holder=self.outfeed_holder,
                expected_revision=command["state_revision"],
            )
            if accepted.id != receipt.id:
                raise CustodyError("Observation was already committed to another receipt")
