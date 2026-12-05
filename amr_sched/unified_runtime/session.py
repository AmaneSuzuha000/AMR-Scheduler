"""Single-writer orchestration, bidirectional causal coupling, and committed frames."""

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, replace
from math import isfinite
from threading import RLock
from typing import Protocol

from tools.wheelset_scene.front_flow import ORIGIN
from tools.wheelset_scene.whole_line_runtime import FULL_STAGES, STORED_JOB, STORAGE_UNLOAD, WholeLineRuntime

from amr_sched.rf_mars.simulator import RunConfig

from .algorithm_registry import AlgorithmRegistry, default_algorithm_registry
from .clock import ClockCheckpoint, VirtualClock
from .custody import CustodyStore
from .models import (
    AlgorithmProvenance, AssignedUnit, BayId, CarrierId, ContractStage, DataSourceMode,
    FrameEnvelope, HolderId, JobId, KittingMode, LineId, ObservationEnvelope, Receipt,
    ReceiptId, SessionId, StageId, UnitId, WorkpieceId, plain,
)
from .rf_mars_engine import EngineCheckpoint, RFMarsEngine
from .scenario_loader import ScenarioSpec, load_scenario
from .whole_line_adapter import WholeLineAdapter, WholeLineCheckpoint


class AlgorithmResolver(Protocol):
    """Creation-time hook for Stage E4 provider resolution and provenance."""

    def resolve(self, *, scenario: ScenarioSpec, mode: DataSourceMode, seed: int) -> tuple[AlgorithmProvenance, ...]:
        """Return provenance for active providers without mutating operational state."""
        ...


@dataclass(frozen=True, slots=True)
class SessionCheckpoint:
    """An in-process savepoint belonging to one session, including causal coupling state."""

    owner: object
    clock: ClockCheckpoint
    engine: EngineCheckpoint | None
    whole_line: WholeLineCheckpoint | None
    latest: FrameEnvelope
    frames: tuple[FrameEnvelope, ...]
    replay_cursor: int
    evidence: ObservationEnvelope | None
    physical_seen: frozenset[tuple[str, int]]
    coupled_infeed_queue: tuple[dict, ...] = ()
    coupled_waiting_wagons: tuple[int, ...] = ()
    coupled_certified_pool: tuple[tuple[str, AssignedUnit], ...] = ()
    coupled_lineage: dict | None = None
    coupled_return_wp: dict | None = None
    rf_receipt_seq: int = 0
    handoff_delay_s: float = 0.0


class UnifiedSession:
    """Own one writer, timeline, revision counter, and authoritative state per session."""

    def __init__(self, session_id: str, scenario: str | ScenarioSpec = 'MAP01_v2', *,
                 mode: DataSourceMode = DataSourceMode.SIMULATION_LIVE,
                 workload=None, config: RunConfig = RunConfig(), tick_s: float = 1,
                 shift_calendar=None, reservation_backend: str = 'auto',
                 recording=(), wall_clock=None, freshness_s: float = 5,
                 whole_line_capacity: int = 2, simulate_whole_line: bool = True,
                 algorithm_registry: AlgorithmRegistry | AlgorithmResolver | None = None,
                 planner=None, algorithm_selections=None, frame_retention: int | None = None,
                 traffic_mode: str = 'FOLLOW', enforce_clearance: bool = True,
                 couple_wheelset_line: bool = True,
                 kitting_mode: KittingMode = KittingMode.SERIAL_MATCHED):
        """Initialize the simulation or read-only source, without starting background work."""
        if not session_id or not isfinite(tick_s) or tick_s <= 0 or not isfinite(freshness_s) or freshness_s < 0:
            raise ValueError('Session ID, positive tick, and nonnegative freshness are required')
        self._session_id = SessionId(session_id)
        self._scenario = load_scenario(scenario) if isinstance(scenario, str) else scenario
        self._mode = DataSourceMode(mode)
        self._kitting_mode = KittingMode(kitting_mode)
        self._couple_wheelset_line = bool(couple_wheelset_line)
        self._writer = RLock()
        self._owner = object()
        self._clock = VirtualClock(wall_clock)
        self._tick_s = tick_s
        self._freshness_s = freshness_s
        self._evidence = None
        self._physical_seen = set()
        self._recording = tuple(recording)
        if self._recording and self._mode is not DataSourceMode.OFFLINE_REPLAY:
            raise ValueError('A recording requires OFFLINE_REPLAY')
        for i, frame in enumerate(self._recording):
            if not isinstance(frame, FrameEnvelope):
                raise TypeError('Replay recordings require versioned FrameEnvelope records')
            if i:
                previous = self._recording[i - 1]
                if (frame.session_id != previous.session_id or frame.mode != previous.mode
                        or frame.frame_seq <= previous.frame_seq or frame.state_revision <= previous.state_revision
                        or frame.sim_time_s < previous.sim_time_s):
                    raise ValueError('Recording must be one ordered stream of committed frames')
        self._cursor = 0
        self._engine = None
        self._whole_line = None
        self._custody = CustodyStore()
        self._autofeedback = simulate_whole_line
        self._coupled_infeed_queue: list[dict] = []
        self._coupled_waiting_wagons: list[int] = []
        self._coupled_certified_pool: list[tuple[str, AssignedUnit]] = []
        self._coupled_lineage: dict[str, dict] = {}
        self._coupled_return_wp: dict[int, WorkpieceId] = {}
        self._rf_receipt_seq = 0
        self._handoff_delay_s = 0.0
        self._alerts: list[dict] = []

        registry = (algorithm_registry if isinstance(algorithm_registry, AlgorithmRegistry)
                    else default_algorithm_registry())
        providers = registry.resolve_session(mode=self._mode, seed=config.seed, planner=planner,
                                             selections=algorithm_selections)
        algorithms = ()
        if self._mode is DataSourceMode.SIMULATION_LIVE:
            headway, dock, dispatch, rolling, _ = (provider.implementation for provider in providers)
            if registry.force_fallback:
                if reservation_backend == 'native':
                    raise ValueError('Incompatible selection: forced fallback with native reservations')
                reservation_backend = 'python_fallback'
            self._engine = RFMarsEngine(
                self._scenario, workload, config, clock=self._clock,
                shift_calendar=shift_calendar, reservation_backend=reservation_backend,
                headway=headway, dispatch_policy=dispatch, rolling_policy=rolling,
                traffic_mode=traffic_mode, enforce_clearance=enforce_clearance,
                couple_wheelset_line=self._couple_wheelset_line,
                on_wheelset_disassembled=self._on_rf_disassembled,
                on_wheelset_outbound_delivered=self._on_rf_outbound_delivered,
                on_wheelset_transport_event=self._on_rf_transport_event,
            )
            self._whole_line = WholeLineAdapter(
                WholeLineRuntime(f'{session_id}:whole-line', capacity=whole_line_capacity),
                custody=self._custody, simulate_devices=simulate_whole_line, headway=headway, docking=dock,
            )
            algorithms = (self._engine.provenance, *(provider.provenance for provider in providers))
            if algorithm_registry is not None and not isinstance(algorithm_registry, AlgorithmRegistry):
                algorithms += tuple(algorithm_registry.resolve(scenario=self._scenario, mode=self._mode, seed=config.seed))
        self._algorithms = algorithms
        if frame_retention is not None and frame_retention < 1:
            raise ValueError('Frame retention must be positive')
        self._frame_retention = frame_retention
        self._frames = []
        self._latest = self._build_frame(0, 0)

    @property
    def mode(self) -> DataSourceMode:
        """Return the immutable session-wide source mode."""
        return self._mode

    @property
    def latest_frame(self) -> FrameEnvelope:
        """Return the immutable committed view, including the initial revision zero."""
        with self._writer:
            return self._latest

    @property
    def frames(self) -> tuple[FrameEnvelope, ...]:
        """Return only frames published by successful ticks or cursor advancement."""
        with self._writer:
            return tuple(self._frames)

    def status(self):
        """Return mode, cursor and availability from the last committed frame."""
        with self._writer:
            f = self._latest
            return dict(session_id=f.session_id, mode=f.mode.value, data_source=f.data_source.value,
                        scenario_id=self._scenario.scenario_id, frame_seq=f.frame_seq, state_revision=f.state_revision,
                        sim_time_s=f.sim_time_s, actuation_enabled=f.actuation_enabled,
                        input_freshness=plain(f.input_freshness), replay_cursor=self._cursor,
                        algorithms=plain(f.algorithms), schema_version=f.schema_version)

    def add_alert(self, code: str, message: str, **extra) -> None:
        """Record a diagnostic or fault alert in session state."""
        with self._writer:
            self._alerts.append(dict(code=code, message=message, sim_time_s=self._clock.now_s, **extra))

    def set_handoff_delay(self, extra_delay_s: float) -> None:
        """Inject extra communication/handoff delay onto WholeLine simulated execution."""
        with self._writer:
            if not isfinite(extra_delay_s) or extra_delay_s < 0:
                raise ValueError('Handoff delay must be finite and nonnegative')
            self._handoff_delay_s = float(extra_delay_s)

    def admit_whole_line(self, job_id, at_s, *, observation, workpiece_id=None, assigned_unit=None,
                         expected_serial=None):
        """Schedule admission for a job with identified infeed evidence."""
        with self._writer:
            if self._whole_line is None:
                raise PermissionError('Only simulation sessions accept job commands')
            if assigned_unit is None and self._autofeedback:
                assigned_unit = AssignedUnit(UnitId(f'simulated:{workpiece_id or job_id}'))
            return self._clock.schedule(at_s, 'admit', dict(job_id=job_id, observation=observation,
                                                          workpiece_id=workpiece_id, assigned_unit=assigned_unit,
                                                          expected_serial=expected_serial))

    def submit_observation(self, observation: ObservationEnvelope):
        """Schedule external evidence without mutating the last committed revision."""
        with self._writer:
            if self._mode is DataSourceMode.OFFLINE_REPLAY:
                raise PermissionError('Offline replay accepts only recorded frames')
            return self._clock.schedule(observation.sim_time_s, 'observe', observation)

    def checkpoint(self) -> SessionCheckpoint:
        """Capture the writer, all pending inputs, causal queues, and committed frontier."""
        with self._writer:
            return SessionCheckpoint(
                self._owner, self._clock.checkpoint(),
                self._engine.checkpoint() if self._engine else None,
                self._whole_line.checkpoint() if self._whole_line else None,
                self._latest, tuple(self._frames), self._cursor,
                self._evidence, frozenset(self._physical_seen),
                deepcopy(tuple(self._coupled_infeed_queue)),
                tuple(self._coupled_waiting_wagons),
                tuple(self._coupled_certified_pool),
                deepcopy(self._coupled_lineage),
                dict(self._coupled_return_wp),
                self._rf_receipt_seq,
                self._handoff_delay_s,
            )

    def restore(self, state: SessionCheckpoint) -> None:
        """Restore this session to a savepoint, discarding later local publications."""
        with self._writer:
            if state.owner is not self._owner:
                raise ValueError('Checkpoint belongs to a different session')
            if self._engine:
                self._engine.restore(state.engine)
            if self._whole_line:
                self._whole_line.restore(state.whole_line)
                self._custody = self._whole_line.custody
            self._clock.restore(state.clock)
            self._latest, self._frames = state.latest, list(state.frames)
            self._cursor, self._evidence = state.replay_cursor, state.evidence
            self._physical_seen = set(state.physical_seen)
            self._coupled_infeed_queue = deepcopy(list(state.coupled_infeed_queue))
            self._coupled_waiting_wagons = list(state.coupled_waiting_wagons)
            self._coupled_certified_pool = list(state.coupled_certified_pool)
            self._coupled_lineage = deepcopy(state.coupled_lineage or {})
            self._coupled_return_wp = dict(state.coupled_return_wp or {})
            self._rf_receipt_seq = state.rf_receipt_seq
            self._handoff_delay_s = state.handoff_delay_s

    def step(self, dt_s=None):
        """Advance one tick, or consume the next stored revision in offline mode."""
        with self._writer:
            if self._mode is DataSourceMode.OFFLINE_REPLAY and dt_s is None:
                return self.replay_next()
            dt_s = self._tick_s if dt_s is None else dt_s
            if not isfinite(dt_s) or dt_s <= 0:
                raise ValueError('Tick must be finite and positive')
            return self.step_to(self._clock.now_s + dt_s)

    def step_to(self, target_s):
        """Commit one atomic tick through an inclusive logical frontier."""
        with self._writer:
            self._clock.validate_target(target_s)
            if self._mode is DataSourceMode.OFFLINE_REPLAY:
                last = None
                while self._cursor < len(self._recording) and self._recording[self._cursor].sim_time_s <= target_s:
                    last = self.replay_next()
                return last
            state = self.checkpoint()
            try:
                self._advance(target_s)
                frame = self._build_frame(self._latest.frame_seq + 1, self._latest.state_revision + 1)
            except Exception:
                self.restore(state)
                raise
            self._publish(frame)
            return frame

    def run(self, until_s=None):
        """Repeat the same tick transaction through the selected bound."""
        with self._writer:
            if self._mode is DataSourceMode.OFFLINE_REPLAY and until_s is None:
                while self.replay_next() is not None:
                    pass
                return self._latest
            if until_s is None:
                if self._engine is None:
                    raise ValueError('A finite time bound is required for deferred observation')
                until_s = self._engine.config.horizon_s
            self._clock.validate_target(until_s)
            if self._mode is DataSourceMode.OFFLINE_REPLAY:
                return self.step_to(until_s) or self._latest
            if self._engine and until_s > self._engine.config.horizon_s:
                raise ValueError('Target exceeds the engine horizon')
            while self._clock.now_s < until_s:
                self.step_to(min(until_s, self._clock.now_s + self._tick_s))
            return self._latest

    def replay_next(self):
        """Publish precisely the next recorded revision; never execute its commands."""
        with self._writer:
            if self._mode is not DataSourceMode.OFFLINE_REPLAY:
                raise PermissionError('Only offline sessions have a replay cursor')
            if self._cursor == len(self._recording):
                return None
            source = self._recording[self._cursor]
            frame = replace(source, session_id=self._session_id, mode=self._mode, data_source=self._mode,
                            frame_seq=self._latest.frame_seq + 1, state_revision=self._latest.state_revision + 1,
                            actuation_enabled=False, input_freshness={'availability': 'recorded', 'fresh': None},
                            source_provenance={**source.source_provenance, 'recorded_mode': source.mode.value,
                                               'recorded_session_id': source.session_id, 'recorded_frame_seq': source.frame_seq,
                                               'recorded_revision': source.state_revision})
            self._clock.advance_to(frame.sim_time_s)
            self._cursor += 1
            self._publish(frame)
            return frame

    def _publish(self, frame):
        self._frames.append(frame)
        if self._frame_retention is not None and len(self._frames) > self._frame_retention:
            del self._frames[:-self._frame_retention]
        self._latest = frame

    def _next_rf_obs(self, job_id: str, stage_id: str, *, line_id: str = 'rf-mars',
                     carrier_id: str | None = None, bay_id: str | None = None,
                     workpiece_id: WorkpieceId | None = None, unit: AssignedUnit | None = None,
                     time_s: float = 0.0) -> ObservationEnvelope:
        self._rf_receipt_seq += 1
        return ObservationEnvelope(
            source_id='rf_mars_custody', seq=self._rf_receipt_seq, sim_time_s=time_s, state_revision=0,
            job_id=JobId(job_id), stage_id=StageId(stage_id), line_id=LineId(line_id),
            carrier_id=(CarrierId(carrier_id) if carrier_id else None),
            bay_id=(BayId(bay_id) if bay_id else None),
            workpiece_id=workpiece_id, attempt=0,
            unit_id=(unit.unit_id if unit else None), serial_no=(unit.serial_no if unit else None),
            family_id=(unit.family_id if unit else None), lot_id=(unit.lot_id if unit else None),
        )

    def _on_rf_disassembled(self, wagon, facility: str, now: float) -> None:
        w = wagon.spec.id
        wp = WorkpieceId(f'WS-W{w}')
        serial = f'SN-W{w}-WS'
        unit = AssignedUnit(UnitId(f'unit-{wp}'), serial, 'wheelset', 'lot-rf')
        expected = serial if self._kitting_mode is KittingMode.SERIAL_MATCHED else None
        self._custody.register_workpiece(
            wp, kitting_mode=self._kitting_mode, current_holder=HolderId(facility),
            expected_serial=expected, eligible_family='wheelset', assigned_unit=unit,
        )
        out_job = JobId(f'rf-outbound-W{w}')
        self._custody.record_receipt(Receipt(
            ReceiptId(f'rf-mars:{out_job}:0:{ContractStage.TASK_RELEASE.value}'),
            ContractStage.TASK_RELEASE, None, out_job, LineId('rf-mars'), wp, None, 0, now,
        ))
        self._coupled_lineage[str(wp)] = {
            'wagon_id': w,
            'workpiece_id': str(wp),
            'kitting_mode': self._kitting_mode.value,
            'expected_serial': expected,
            'actual_serial': serial,
            'disassembled_s': now,
            'outbound_delivered_s': None,
            'whole_line_admitted_s': None,
            'whole_line_completed_s': None,
            'return_delivered_s': None,
            'assembly_started_s': None,
            'return_source_workpiece': str(wp),
        }

    def _rf_custody_job_and_wp(self, job) -> tuple[JobId, WorkpieceId] | tuple[None, None]:
        w = job.wagon
        if w is None:
            return None, None
        job_id = JobId(f'rf-{job.phase}-W{w}')
        if job.phase == 'outbound':
            return job_id, WorkpieceId(f'WS-W{w}')
        return job_id, self._coupled_return_wp.get(w, WorkpieceId(f'WS-W{w}'))

    def _on_rf_transport_event(self, event_kind: str, job, agent, now: float) -> None:
        job_id, wp = self._rf_custody_job_and_wp(job)
        if job_id is None or wp not in self._custody.workpieces:
            return
        cid = CarrierId(f'rf-agv-{agent.id}')
        line_id = LineId('rf-mars')
        rid = lambda st: ReceiptId(f'rf-mars:{job_id}:0:{st.value}')
        if event_kind == 'assigned':
            parent = rid(ContractStage.TASK_RELEASE)
            for st in (ContractStage.ROUTE_REQUEST, ContractStage.CLAIM, ContractStage.MOTION_GRANT):
                r = Receipt(rid(st), st, parent, job_id, line_id, wp, cid, 0, now)
                self._custody.record_receipt(r)
                parent = r.id
        elif event_kind == 'picked':
            piece = self._custody.workpieces[wp]
            obs = self._next_rf_obs(str(job_id), 'rf_pickup', carrier_id=str(cid),
                                    bay_id=job.origin, workpiece_id=wp, unit=piece.assigned_unit, time_s=now)
            self._custody.record_receipt(
                Receipt(rid(ContractStage.MOTION_RECEIPT), ContractStage.MOTION_RECEIPT,
                        rid(ContractStage.MOTION_GRANT), job_id, line_id, wp, cid, 0, now),
                observation=obs, to_holder=HolderId(str(cid)), expected_revision=0,
            )
        elif event_kind == 'delivered':
            self._custody.record_receipt(Receipt(
                rid(ContractStage.ROUTE_RECEIPT), ContractStage.ROUTE_RECEIPT,
                rid(ContractStage.MOTION_RECEIPT), job_id, line_id, wp, cid, 0, now,
            ))
            dest = f'rf-dock:{job.destination}' if job.phase == 'outbound' else job.destination
            piece = self._custody.workpieces[wp]
            obs = self._next_rf_obs(str(job_id), f'rf_{job.phase}_delivery', carrier_id=str(cid),
                                    bay_id=job.destination, workpiece_id=wp, unit=piece.assigned_unit, time_s=now)
            self._custody.record_receipt(
                Receipt(rid(ContractStage.DELIVERY_RECEIPT), ContractStage.DELIVERY_RECEIPT,
                        rid(ContractStage.ROUTE_RECEIPT), job_id, line_id, wp, cid, 0, now),
                observation=obs, to_holder=HolderId(dest), expected_revision=0,
            )
            if job.phase == 'return' and str(WorkpieceId(f'WS-W{job.wagon}')) in self._coupled_lineage:
                self._coupled_lineage[f'WS-W{job.wagon}']['return_delivered_s'] = now

    def _on_rf_outbound_delivered(self, wagon, job, agent, now: float) -> None:
        w = wagon.spec.id
        wp = WorkpieceId(f'WS-W{w}')
        unit = self._custody.workpieces[wp].assigned_unit
        if str(wp) in self._coupled_lineage:
            self._coupled_lineage[str(wp)]['outbound_delivered_s'] = now
        self._coupled_infeed_queue.append({'wagon_id': w, 'workpiece_id': str(wp), 'unit': unit, 'ready_s': now})

    def _drain_coupled_infeed(self, now: float) -> None:
        if not self._couple_wheelset_line or self._whole_line is None or not self._coupled_infeed_queue:
            return
        runtime = self._whole_line.runtime
        active_cap = max(1, min(2, runtime.places[0].capacity))
        while self._coupled_infeed_queue:
            active_jobs = sum(1 for st in runtime.jobs.values() if st['state'] != 'complete')
            if active_jobs >= active_cap:
                break
            free_infeed = runtime.available_bay('infeed')
            if free_infeed is None:
                break
            item = self._coupled_infeed_queue.pop(0)
            w = item['wagon_id']
            wp = WorkpieceId(item['workpiece_id'])
            unit = item['unit']
            # Transfer custody cleanly from RF-MARS wheelset staging dock to the WholeLine infeed bay.
            handoff_job = JobId(f'infeed-load-W{w}')
            handoff_line = LineId('whole-line-infeed')
            loader_id = CarrierId('whole-line-infeed-loader')
            prev_id = None
            for st in (
                ContractStage.TASK_RELEASE, ContractStage.ROUTE_REQUEST, ContractStage.CLAIM,
                ContractStage.MOTION_GRANT, ContractStage.MOTION_RECEIPT,
                ContractStage.ROUTE_RECEIPT, ContractStage.DELIVERY_RECEIPT,
            ):
                cid = None if st is ContractStage.TASK_RELEASE else loader_id
                rid = ReceiptId(f'handoff:{handoff_job}:0:{st.value}')
                rec = Receipt(rid, st, prev_id, handoff_job, handoff_line, wp, cid, 0, now)
                if st is ContractStage.MOTION_RECEIPT:
                    obs = self._next_rf_obs(str(handoff_job), 'infeed_pick', line_id=str(handoff_line),
                                            carrier_id=str(loader_id), workpiece_id=wp, unit=unit, time_s=now)
                    self._custody.record_receipt(rec, observation=obs, to_holder=HolderId(str(loader_id)), expected_revision=0)
                elif st is ContractStage.DELIVERY_RECEIPT:
                    obs = self._next_rf_obs(str(handoff_job), 'infeed_place', line_id=str(handoff_line),
                                            carrier_id=str(loader_id), bay_id=free_infeed, workpiece_id=wp, unit=unit, time_s=now)
                    self._custody.record_receipt(rec, observation=obs, to_holder=HolderId(free_infeed), expected_revision=0)
                else:
                    self._custody.record_receipt(rec)
                prev_id = rid

            expected = unit.serial_no if self._kitting_mode is KittingMode.SERIAL_MATCHED else None
            obs_payload = dict(entity=f'WS-W{w}', xyz=ORIGIN, velocity=(0, 0, 0), omega=0,
                               probe=0, probe_velocity=0, time_s=now)
            accepted = self._whole_line.admit(
                JobId(f'WS-W{w}'), now, observation=obs_payload, workpiece_id=wp,
                assigned_unit=unit, expected_serial=expected,
            )
            if not accepted:
                raise RuntimeError(f'Coupled WholeLine admission rejected for WS-W{w}')
            self._coupled_waiting_wagons.append(w)
            self._coupled_lineage[str(wp)]['whole_line_admitted_s'] = now

    def _on_whole_line_wheelset_completed(self, job_id: str, now: float) -> None:
        if not self._couple_wheelset_line or self._engine is None or not job_id.startswith('WS-W'):
            return
        w_finished = int(job_id.removeprefix('WS-W'))
        wp_finished = WorkpieceId(job_id)
        out_unit = self._custody.workpieces[wp_finished].assigned_unit
        if self._kitting_mode is KittingMode.SERIAL_MATCHED:
            if w_finished in self._coupled_waiting_wagons:
                self._coupled_waiting_wagons.remove(w_finished)
            target_w = w_finished
            return_wp = wp_finished
            actual_serial = out_unit.serial_no if out_unit else f'SN-W{w_finished}-WS'
        else:
            self._coupled_certified_pool.append((job_id, out_unit))
            target_w = self._coupled_waiting_wagons.pop(0) if self._coupled_waiting_wagons else w_finished
            pool_job, pool_unit = self._coupled_certified_pool.pop(0)
            return_wp = WorkpieceId(pool_job)
            actual_serial = pool_unit.serial_no if pool_unit else f'SN-W{w_finished}-WS'

        self._coupled_return_wp[target_w] = return_wp
        lin = self._coupled_lineage.get(f'WS-W{target_w}')
        if lin is not None:
            lin['whole_line_completed_s'] = now
            lin['actual_serial'] = actual_serial
            lin['return_source_workpiece'] = str(return_wp)

        ret_job = self._engine.complete_coupled_wheelset(target_w, now)
        if ret_job is not None:
            ret_job_id = JobId(f'rf-return-W{target_w}')
            self._custody.record_receipt(Receipt(
                ReceiptId(f'rf-mars:{ret_job_id}:0:{ContractStage.TASK_RELEASE.value}'),
                ContractStage.TASK_RELEASE, None, ret_job_id, LineId('rf-mars'), return_wp, None, 0, now,
            ))

    def _advance(self, target):
        if self._engine and target > self._engine.config.horizon_s:
            raise ValueError('Target exceeds the engine horizon')
        while True:
            t_clock = self._clock.peek_next_time()
            t_engine = self._engine.next_event_s if self._engine is not None else None
            candidates = [t for t in (t_clock, t_engine) if t is not None and t <= target]
            if not candidates:
                break
            time = min(candidates)
            self._move_frontier(time)
            for event in self._clock.pop_due(time):
                if event.event_type == 'admit':
                    if not self._whole_line.admit(now=time, **event.payload):
                        raise ValueError(f"WholeLine admission rejected: {event.payload['job_id']}")
                elif event.event_type == 'observe':
                    self._observe(event.payload, time)
                else:
                    raise ValueError(f'Unknown session input {event.event_type}')
            if self._couple_wheelset_line:
                self._drain_coupled_infeed(time)
            if self._whole_line:
                self._dispatch_whole_line(time)
            if self._engine is not None and self._engine.dirty:
                self._engine._advance_to(time)
        self._move_frontier(target)
        if self._couple_wheelset_line:
            self._drain_coupled_infeed(target)
        if self._whole_line is not None:
            self._whole_line.advance_time(target)

    def _move_frontier(self, time):
        if self._engine is not None:
            self._engine._advance_to(time)
        else:
            self._clock.advance_to(time)

    def _observe(self, evidence, time):
        if self._whole_line is not None:
            active_cmd = self._whole_line._commands.get(evidence.job_id)
            is_unload = bool(active_cmd and active_cmd.get('kind') == 'unload' and evidence.job_id != STORED_JOB)
            accepted = self._whole_line.observe(evidence, now=time)
            if not accepted and evidence.source_id == 'unified_simulated_whole_line':
                raise RuntimeError(f'Simulated completion rejected: {evidence.command_id}')
            if accepted and is_unload and self._couple_wheelset_line:
                self._on_whole_line_wheelset_completed(evidence.job_id, time)
        elif evidence.identity not in self._physical_seen:
            self._physical_seen.add(evidence.identity)
            self._evidence = evidence

    def _dispatch_whole_line(self, time):
        rt = self._whole_line.runtime
        has_active_job = any(st['state'] != 'complete' for st in rt.jobs.values())
        if not has_active_job and rt.storage.occupant is None:
            return
        commands = self._whole_line.dispatch(time)
        unload = self._whole_line.begin_unload(time)
        if unload:
            commands.append(unload)
        if not self._autofeedback:
            return
        poses = {p.id: p.target for p in self._whole_line.runtime.places}
        for command in commands:
            target = STORAGE_UNLOAD if command['kind'] == 'unload' else poses[command['stage_id']]
            step_delay = 1.0 + (self._handoff_delay_s if command['kind'] == 'transfer' else 0.0)
            at = time + step_delay
            self._clock.schedule(at, 'observe', ObservationEnvelope(
                source_id='unified_simulated_whole_line', seq=self._clock.next_sequence, sim_time_s=at,
                state_revision=command['state_revision'], job_id=command['job_id'], stage_id=command['stage_id'],
                line_id=command['line_id'], carrier_id=command['carrier_id'], bay_id=command['bay_id'],
                workpiece_id=command['workpiece_id'], command_id=command['id'], attempt=command['attempt'],
                evidence=dict(entity=command['job_id'], xyz=target, velocity=(0, 0, 0), omega=0,
                              probe=0, probe_velocity=0, time_s=at),
            ))

    def _whole_line_view(self):
        adapter = self._whole_line
        runtime = adapter.runtime
        return dict(line_id=adapter.line_id, stages=[s['id'] for s in FULL_STAGES],
                    jobs=runtime.jobs, completed=runtime.completed, commands=runtime.commands,
                    events=[{k: v for k, v in e.items() if k != 'snapshot'} for e in runtime.events],
                    bay_occupants=adapter.bay_occupants, bay_reservations=adapter.bay_reservations,
                    pending_commands=adapter.active_commands())

    def _build_frame(self, seq, revision):
        now = self._clock.now_s
        provenance = dict(
            scenario_id=self._scenario.scenario_id,
            source_paths=self._scenario.source_paths,
            asset_origin=self._scenario.asset_origin,
            asset_sha256=self._scenario.asset_sha256,
            couple_wheelset_line=self._couple_wheelset_line,
            kitting_mode=self._kitting_mode.value,
        )
        kpis, state, freshness = {}, {}, {}
        lines, carriers, stations, custody, receipts, alerts = (), (), (), (), (), ()
        if self._engine is not None:
            rf = self._engine.snapshot()
            for lin in self._coupled_lineage.values():
                w = lin['wagon_id']
                if w in self._engine.wagons:
                    lin['assembly_started_s'] = self._engine.wagons[w].assembly_start_s
            whole = self._whole_line_view()
            state = dict(rf_mars=rf, whole_line=whole, coupled_lineage=plain(self._coupled_lineage))
            freshness = dict(availability='simulated', fresh=True, observed_at_s=now, age_s=0)
            provenance['whole_line_evidence'] = 'simulated_device_effects' if self._autofeedback else 'external_observations'
            provenance['traffic_scenario_id'] = self._engine.topology.name
            provenance['traffic_evidence'] = f'{self._engine.traffic_mode.lower()}_guarded_simulation'
            kpis = dict(shift=rf['shift'], safety=rf['safety'], liveness=rf['liveness'], minimum_slack=rf['minimum_slack'])
            lines = rf['lines']
            carriers = (*rf['carriers'], *(dict(id=cid, transport_job=self._whole_line.carrier_occupants.get(cid))
                                           for cid in self._whole_line.runtime.carrier_ids))
            stations = rf['stations']
            custody = tuple(dict(plain(piece), rejected_serial=self._whole_line.rejected_serial(piece.workpiece_id))
                            for piece in self._whole_line.custody.workpieces.values())
            receipts = self._whole_line.custody.receipts
            alerts = tuple(self._alerts)
        elif self._mode is DataSourceMode.PHYSICAL_F3_DEFERRED:
            observed = self._evidence.sim_time_s if self._evidence else None
            age = now - observed if observed is not None else None
            fresh = age is not None and age <= self._freshness_s and not self._evidence.evidence.get('stale', False)
            freshness = dict(availability='unavailable' if age is None else 'observed',
                             fresh=fresh, age_s=age, observed_at_s=observed)
            state = dict(observation=plain(self._evidence))
            alerts = (dict(code='F3_DEFERRED', message='Physical actuation is disabled'),)
        else:
            freshness = dict(availability='not_started' if self._recording else 'unavailable', fresh=None)
        return FrameEnvelope(session_id=self._session_id, mode=self._mode, data_source=self._mode,
                             frame_seq=seq, state_revision=revision, sim_time_s=now, wall_time_s=self._clock.wall_time(),
                             actuation_enabled=False, source_provenance=provenance, input_freshness=freshness,
                             algorithms=tuple(replace(p, input_revision=revision) for p in self._algorithms),
                             kpis=kpis, state=state, lines=lines, carriers=carriers, stations=stations,
                             custody=custody, receipts=receipts, alerts=alerts)
