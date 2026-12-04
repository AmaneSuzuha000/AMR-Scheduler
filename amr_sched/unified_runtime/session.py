"""Single-writer orchestration and committed frames for the unified runtime."""

from dataclasses import dataclass, replace
from math import isfinite
from threading import RLock
from typing import Protocol

from tools.wheelset_scene.whole_line_runtime import FULL_STAGES, STORAGE_UNLOAD, WholeLineRuntime

from amr_sched.rf_mars.simulator import RunConfig

from .algorithm_registry import AlgorithmRegistry, default_algorithm_registry
from .clock import ClockCheckpoint, VirtualClock
from .custody import CustodyStore
from .models import (
    AlgorithmProvenance, AssignedUnit, DataSourceMode, FrameEnvelope, ObservationEnvelope, SessionId, UnitId, plain,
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
    """An in-process savepoint belonging to one session, including its publication cursor."""

    owner: object
    clock: ClockCheckpoint
    engine: EngineCheckpoint | None
    whole_line: WholeLineCheckpoint | None
    latest: FrameEnvelope
    frames: tuple[FrameEnvelope, ...]
    replay_cursor: int
    evidence: ObservationEnvelope | None
    physical_seen: frozenset[tuple[str, int]]


class UnifiedSession:
    """Own one writer, timeline, revision counter, and authoritative state per session."""

    def __init__(self, session_id: str, scenario: str | ScenarioSpec = 'MAP01_v2', *,
                 mode: DataSourceMode = DataSourceMode.SIMULATION_LIVE,
                 workload=None, config: RunConfig = RunConfig(), tick_s: float = 1,
                 shift_calendar=None, reservation_backend: str = 'auto',
                 recording=(), wall_clock=None, freshness_s: float = 5,
                 whole_line_capacity: int = 2, simulate_whole_line: bool = True,
                 algorithm_registry: AlgorithmRegistry | AlgorithmResolver | None = None,
                 planner=None, algorithm_selections=None, frame_retention: int | None = None):
        """Initialize the simulation or read-only source, without starting background work."""
        if not session_id or not isfinite(tick_s) or tick_s <= 0 or not isfinite(freshness_s) or freshness_s < 0:
            raise ValueError('Session ID, positive tick, and nonnegative freshness are required')
        self._session_id = SessionId(session_id)
        self._scenario = load_scenario(scenario) if isinstance(scenario, str) else scenario
        self._mode = DataSourceMode(mode)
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
        self._autofeedback = simulate_whole_line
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
            self._engine = RFMarsEngine(self._scenario, workload, config, clock=self._clock,
                                        shift_calendar=shift_calendar, reservation_backend=reservation_backend,
                                        headway=headway, dispatch_policy=dispatch, rolling_policy=rolling)
            self._whole_line = WholeLineAdapter(
                WholeLineRuntime(f'{session_id}:whole-line', capacity=whole_line_capacity),
                custody=CustodyStore(), simulate_devices=simulate_whole_line, headway=headway, docking=dock,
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
        """Capture the writer, all pending inputs, and the committed publication frontier."""
        with self._writer:
            return SessionCheckpoint(self._owner, self._clock.checkpoint(),
                                     self._engine.checkpoint() if self._engine else None,
                                     self._whole_line.checkpoint() if self._whole_line else None,
                                     self._latest, tuple(self._frames), self._cursor,
                                     self._evidence, frozenset(self._physical_seen))

    def restore(self, state: SessionCheckpoint) -> None:
        """Restore this session to a savepoint, discarding later local publications."""
        with self._writer:
            if state.owner is not self._owner:
                raise ValueError('Checkpoint belongs to a different session')
            if self._engine:
                self._engine.restore(state.engine)
            if self._whole_line:
                self._whole_line.restore(state.whole_line)
            self._clock.restore(state.clock)
            self._latest, self._frames = state.latest, list(state.frames)
            self._cursor, self._evidence = state.replay_cursor, state.evidence
            self._physical_seen = set(state.physical_seen)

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

    def _advance(self, target):
        if self._engine and target > self._engine.config.horizon_s:
            raise ValueError('Target exceeds the engine horizon')
        while (time := self._clock.peek_next_time()) is not None and time <= target:
            self._move_frontier(time)
            for event in self._clock.pop_due(time):
                if event.event_type == 'admit':
                    if not self._whole_line.admit(now=time, **event.payload):
                        raise ValueError(f"WholeLine admission rejected: {event.payload['job_id']}")
                elif event.event_type == 'observe':
                    self._observe(event.payload, time)
                else:
                    raise ValueError(f'Unknown session input {event.event_type}')
            if self._whole_line:
                self._dispatch_whole_line(time)
        self._move_frontier(target)
        if self._whole_line is not None:
            self._whole_line.advance_time(target)

    def _move_frontier(self, time):
        if self._engine is not None:
            self._engine._advance_to(time)
        else:
            self._clock.advance_to(time)

    def _observe(self, evidence, time):
        if self._whole_line is not None:
            accepted = self._whole_line.observe(evidence, now=time)
            if not accepted and evidence.source_id == 'unified_simulated_whole_line':
                raise RuntimeError(f'Simulated completion rejected: {evidence.command_id}')
        elif evidence.identity not in self._physical_seen:
            self._physical_seen.add(evidence.identity)
            self._evidence = evidence

    def _dispatch_whole_line(self, time):
        commands = self._whole_line.dispatch(time)
        unload = self._whole_line.begin_unload(time)
        if unload:
            commands.append(unload)
        if not self._autofeedback:
            return
        poses = {p.id: p.target for p in self._whole_line.runtime.places}
        for command in commands:
            target = STORAGE_UNLOAD if command['kind'] == 'unload' else poses[command['stage_id']]
            at = time + 1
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
        )
        kpis, state, freshness = {}, {}, {}
        lines, carriers, stations, custody, receipts, alerts = (), (), (), (), (), ()
        if self._engine is not None:
            rf = self._engine.snapshot()
            whole = self._whole_line_view()
            state = dict(rf_mars=rf, whole_line=whole)
            freshness = dict(availability='simulated', fresh=True, observed_at_s=now, age_s=0)
            provenance['whole_line_evidence'] = 'simulated_device_effects' if self._autofeedback else 'external_observations'
            provenance['traffic_scenario_id'] = self._engine.topology.name
            provenance['traffic_evidence'] = 'uncalibrated_guarded_simulation'
            kpis = dict(shift=rf['shift'], safety=rf['safety'], liveness=rf['liveness'], minimum_slack=rf['minimum_slack'])
            lines = rf['lines']
            carriers = (*rf['carriers'], *(dict(id=cid, transport_job=self._whole_line.carrier_occupants.get(cid))
                                           for cid in self._whole_line.runtime.carrier_ids))
            stations = rf['stations']
            custody = tuple(dict(plain(piece), rejected_serial=self._whole_line.rejected_serial(piece.workpiece_id))
                            for piece in self._whole_line.custody.workpieces.values())
            receipts = self._whole_line.custody.receipts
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
