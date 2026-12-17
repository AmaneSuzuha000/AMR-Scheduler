"""Single-writer orchestration, bidirectional causal coupling, and committed frames."""

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import asdict, dataclass, replace
from math import isfinite
from pathlib import Path
from threading import RLock
from typing import Any, Literal, Protocol, TYPE_CHECKING

from tools.wheelset_scene.front_flow import ORIGIN
from tools.wheelset_scene.whole_line_runtime import FULL_STAGES, STORED_JOB, STORAGE_UNLOAD, WholeLineRuntime

from amr_sched.rf_mars.simulator import RunConfig

from amr_sched.algorithms.v400_control import V400Flags
from amr_sched.algorithms.unified_dual_coord import UnifiedCoordConfig
from amr_sched.algorithms.hj_coopt import HJCoOptConfig
from amr_sched.algorithms.online_crc_lns import OnlineCRCLNSConfig

from .dynamic_recovery import DynamicRecoveryConfig

from .authority import AuthorityGuard
from .algorithm_registry import AlgorithmRegistry, default_algorithm_registry
from .clock import ClockCheckpoint, VirtualClock
from .commitment_guard import CommitmentPolicyConfig
from .custody import CustodyStore
from .integrated_model import IntegratedScheduleConfig
from .mes_wms_adapter import MesWmsSnapshot, MesWmsStore
from .models import (
    AlgorithmProvenance, AssignedUnit, BayId, CarrierId, ContractStage, DataSourceMode,
    FrameEnvelope, HolderId, JobId, KittingMode, LineId, ObservationEnvelope, Receipt,
    ReceiptId, SessionId, StageId, UnitId, WorkpieceId, plain,
)
from .presets import resolve_preset
from .r3_runtime import R3Config
from .rf_mars_engine import EngineCheckpoint, RFMarsEngine
from .scenario_loader import ScenarioSpec, load_scenario
from .subline_tracker import SublineSnapshot, SublineTracker, subline_kitting_policy
from .v400_config import resolve_v400_runtime
from .whole_line_adapter import WholeLineAdapter, WholeLineCheckpoint


if TYPE_CHECKING:
    from amr_sched.algorithms.core_sched_joint import CoReSchedJointConfig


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
    subline: SublineSnapshot | None = None
    mes_wms: MesWmsSnapshot | None = None
    ndt_rework_seen: frozenset[int] = frozenset()
    scheduled_wl_cmds: frozenset[str] = frozenset()
    scheduled_replenishments: frozenset[str] = frozenset()
    strict_replenishment_dispatch_failures: int = 0
    coupled_in_bays: dict[str, str] | None = None


class UnifiedSession:
    """Own one writer, timeline, revision counter, and authoritative state per session."""

    def __init__(self, session_id: str, scenario: str | ScenarioSpec = 'MAP01_v2', *,
                 mode: DataSourceMode = DataSourceMode.SIMULATION_LIVE,
                 workload=None, config: RunConfig = RunConfig(), tick_s: float = 1,
                 shift_calendar=None, reservation_backend: str = 'auto',
                 recording=(), wall_clock=None, freshness_s: float = 5,
                 whole_line_capacity: int = 2, simulate_whole_line: bool = True,
                 stage_pipeline_specs: Mapping[str, Mapping[str, Any]] | None = None,
                 algorithm_registry: AlgorithmRegistry | AlgorithmResolver | None = None,
                 planner=None, algorithm_selections=None, frame_retention: int | None = None,
                 traffic_mode: str = 'FOLLOW', enforce_clearance: bool = True,
                 conflict_lock_mode: str = 'boundary', bay_capacity_mode: str = 'b7_single_dock',
                 fleet_model: str = 'legacy_nested', dispatch_chaining: bool = False,
                 admission_control_mode: str = 'legacy_fifo', physical_feedback: bool = False,
                 supply_dispatch_mode: Literal['joint', 'sequential_decoupled'] = 'joint',
                 whole_line_timing_mode: Literal['fast', 'realistic_g4'] = 'fast',
                 wheelset_device_scale: float = 1.0,
                 couple_wheelset_line: bool = True, kitting_mode: KittingMode = KittingMode.SERIAL_MATCHED,
                 process_topology_mode: Literal['flat_4branch', 'nested_blocks'] = 'flat_4branch',
                 wms_inventory_mode: Literal['legacy_accounting', 'strict_causal'] = 'legacy_accounting',
                 asrs_physical_dispatch: bool = False,
                 f2_disturbance_profile: Literal['nominal', 'perturbed'] = 'nominal',
                 release_policy: Literal['static', 'conwip_gated', 'rho_release'] = 'static',
                 wip_cap: int = 6,
                 model_preset: str | None = None,
                 initial_inventory: Mapping[str, int | float] | None = None,
                 safety_stock: Mapping[str, int | float] | None = None,
                 reorder_qty: Mapping[str, int | float] | None = None,
                 work_budget_matched: bool = False,
                 repair_class_mix: dict[str, float] | str | None = None,
                 bay_capacities_override: dict[str, int] | None = None,
                 fleet_mix_override: dict[str, int] | None = None,
                 station_priority_mode: str = 'fifo', hj_coopt: HJCoOptConfig | None = None,
                 due_allowance_multiplier: float | None = None, corridor_capacity_factor: int = 1,
                 corridor_lock_padding_factor: float = 1.0, parking_design_fleet_size: int | None = None,
                 wagon_due_overrides=None, wagon_class_overrides=None, forced_wheelset_rework=(), causal_rework=False,
                 enable_commitment_preemption: bool = False, parking_berth_count: int | None = None,
                 home_berth_placement: str = 'distributed_balanced', commitment_policy: CommitmentPolicyConfig | None = None,
                 enable_pdg_liveness: bool = False, traffic_planner_mode: str = 'T0_contiguous',
                 traffic_audit: bool = False, traffic_native: bool = True, preserve_legacy_t0_timing: bool = True,
                 enable_online_crc_lns: bool = False, online_crc_lns_config: OnlineCRCLNSConfig | None = None,
                 enable_core_sched_joint: bool = False, core_sched_config: "CoReSchedJointConfig | None" = None,
                 enable_dynamic_recovery: bool = False, dynamic_recovery_config: DynamicRecoveryConfig | None = None,
                 authority_level: str | None = None, enable_smart_chaining: bool = False,
                 enable_fixed_layout_convoy: bool = False, enable_a1_traffic_org: bool = False,
                 fixed_layout_contract: bool = False, journal_path: str | Path | None = None,
                 enable_corridor_evacuation: bool = False,
                 enable_r3_runtime: bool = False, r3_config: "R3Config | None" = None,
                 enable_v400: bool = False, v400_flags: V400Flags | None = None,
                 v400_coupling: Literal['legacy_coupled', 'orthogonal'] = 'orthogonal',
                 deterministic_v400_budget: bool = False,
                 unified_coord_mode: Literal[
                     'off', 'order_only', 'match_only', 'joint_no_price', 'dual_priced',
                     'camv_action', 'camv_rh', 'm0_bnb', 'm0_bnb_swap', 'ils_rh', 'cpsat_rh',
                     'uok_phys', 'uok_hall', 'uok_transport', 'uok_joint', 'uok_cone',
                     'multistep_alns', 'multistep_cpsat',
                     'uok_rh', 'uok_rh_det', 'uok_rh_no_hall', 'uok_rh_no_val',
                     'uok_rh_no_crn', 'uok_rh_lex', 'he2022_ma', 'ren2022_gpso',
                 ] = 'off',
                 enable_fast_cvcr_tx: bool = False,
                 unified_coord_config: UnifiedCoordConfig | None = None,
                 uok_budget_ms: float = 100.0,
                 uok_max_evals: int = 256,
                 uok_gamma_hall: float = 150.0,
                 uok_rh_config: Any = None,
                 decision_latency_mode: Literal['zero', 'fixed_s', 'measured_wall'] = 'zero',
                 decision_latency_s: float = 0.0):
        """Initialize the simulation or read-only source, without starting background work."""
        _valid_coord_modes = {
            'off', 'order_only', 'match_only', 'joint_no_price', 'dual_priced',
            'camv_action', 'camv_rh', 'm0_bnb', 'm0_bnb_swap', 'ils_rh', 'cpsat_rh',
            'uok_phys', 'uok_hall', 'uok_transport', 'uok_joint', 'uok_cone',
            'multistep_alns', 'multistep_cpsat',
            'uok_rh', 'uok_rh_det', 'uok_rh_no_hall', 'uok_rh_no_val',
            'uok_rh_no_crn', 'uok_rh_lex', 'he2022_ma', 'ren2022_gpso',
        }
        if unified_coord_mode not in _valid_coord_modes:
            raise ValueError(f'unified_coord_mode must be one of {sorted(_valid_coord_modes)}')
        resolved_v400 = resolve_v400_runtime(
            coupling_mode=v400_coupling, enable_v400=enable_v400, v400_flags=v400_flags,
            enable_core_sched_joint=enable_core_sched_joint, core_sched_config=core_sched_config,
            traffic_planner_mode=traffic_planner_mode,
            enable_corridor_evacuation=enable_corridor_evacuation,
            enable_r3_runtime=enable_r3_runtime, physical_feedback=physical_feedback,
        )
        self._v400_config = resolved_v400.config
        self._v400_enabled = resolved_v400.v400_enabled
        v400_flags = resolved_v400.flags
        enable_core_sched_joint = resolved_v400.enable_core_sched_joint
        core_sched_config = resolved_v400.core_sched_config
        traffic_planner_mode = resolved_v400.traffic_planner_mode
        enable_corridor_evacuation = resolved_v400.enable_corridor_evacuation
        enable_r3_runtime = resolved_v400.enable_r3_runtime
        physical_feedback = resolved_v400.physical_feedback
        self._v400_flags = v400_flags
        AuthorityGuard.require_traffic_organization(authority_level, enable_a1_traffic_org)
        if not session_id or not isfinite(tick_s) or tick_s <= 0 or not isfinite(freshness_s) or freshness_s < 0:
            raise ValueError('Session ID, positive tick, and nonnegative freshness are required')
        if conflict_lock_mode not in {'boundary', 'legacy_union'}:
            raise ValueError('conflict_lock_mode must be boundary or legacy_union')
        if bay_capacity_mode not in {'b7_single_dock', 'g4_parallel_bays'}:
            raise ValueError('bay_capacity_mode must be b7_single_dock or g4_parallel_bays')
        if fleet_model not in {'legacy_nested', 'non_nested_5class'}:
            raise ValueError('fleet_model must be legacy_nested or non_nested_5class')
        if admission_control_mode not in {'legacy_fifo', 'escrow_gated'}:
            raise ValueError('admission_control_mode must be legacy_fifo or escrow_gated')
        if supply_dispatch_mode not in {'joint', 'sequential_decoupled'}:
            raise ValueError('supply_dispatch_mode must be joint or sequential_decoupled')
        if whole_line_timing_mode not in {'fast', 'realistic_g4'}:
            raise ValueError('whole_line_timing_mode must be fast or realistic_g4')
        if not isfinite(wheelset_device_scale) or wheelset_device_scale <= 0:
            raise ValueError('wheelset_device_scale must be finite and positive')
        self._wheelset_device_scale = float(wheelset_device_scale)
        if process_topology_mode not in {'flat_4branch', 'nested_blocks'}:
            raise ValueError('process_topology_mode must be flat_4branch or nested_blocks')
        if wms_inventory_mode not in {'legacy_accounting', 'strict_causal'}:
            raise ValueError('wms_inventory_mode must be legacy_accounting or strict_causal')
        if f2_disturbance_profile not in {'nominal', 'perturbed'}:
            raise ValueError('f2_disturbance_profile must be nominal or perturbed')
        if release_policy not in {'static', 'conwip_gated', 'rho_release'}:
            raise ValueError('release_policy must be static, conwip_gated, or rho_release')
        self._integrated = IntegratedScheduleConfig(
            work_budget_matched, repair_class_mix, bay_capacities_override, fleet_mix_override, station_priority_mode,
        )
        self._session_id = SessionId(session_id)
        self._scenario = load_scenario(scenario) if isinstance(scenario, str) else scenario
        self._mode = DataSourceMode(mode)
        self._kitting_mode = KittingMode(kitting_mode)
        self._couple_wheelset_line = bool(couple_wheelset_line)
        self._whole_line_timing_mode = whole_line_timing_mode
        self._conflict_lock_mode = conflict_lock_mode
        self._bay_capacity_mode = bay_capacity_mode
        self._fleet_model = fleet_model
        self._dispatch_chaining = bool(dispatch_chaining)
        self._admission_control_mode = admission_control_mode
        self._supply_dispatch_mode = supply_dispatch_mode
        self._physical_feedback = bool(physical_feedback)
        self._process_topology_mode = process_topology_mode
        self._wms_inventory_mode = wms_inventory_mode
        self._asrs_physical_dispatch = bool(asrs_physical_dispatch)
        self._f2_disturbance_profile = f2_disturbance_profile
        self._release_policy = release_policy
        self._wip_cap = max(1, int(wip_cap))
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
        self._coupled_in_bays: dict[str, str] = {}
        self._rf_receipt_seq = 0
        self._handoff_delay_s = 0.0
        self._alerts: list[dict] = []
        self._subline_tracker = SublineTracker(self._scenario, kitting_mode=self._kitting_mode)
        self._mes_wms = MesWmsStore(
            self._scenario,
            initial_inventory=initial_inventory,
            safety_stock=safety_stock,
            reorder_qty=reorder_qty,
            journal_path=journal_path,
        )
        self._ndt_rework_seen: set[int] = set()
        self._scheduled_wl_cmds: set[str] = set()
        self._scheduled_replenishments: set[str] = set()
        self._strict_replenishment_dispatch_failures = 0
        self._model_preset: str | None = model_preset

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
            wheelset_work = None
            if self._couple_wheelset_line:
                wheelset_work = self.wheelset_device_nominal_s
            self._engine = RFMarsEngine(
                self._scenario, workload, config, clock=self._clock,
                shift_calendar=shift_calendar, reservation_backend=reservation_backend,
                stage_pipeline_specs=stage_pipeline_specs,
                headway=headway, dispatch_policy=dispatch, rolling_policy=rolling,
                traffic_mode=traffic_mode, enforce_clearance=enforce_clearance,
                conflict_lock_mode=conflict_lock_mode, bay_capacity_mode=bay_capacity_mode, fleet_model=fleet_model,
                dispatch_chaining=dispatch_chaining, couple_wheelset_line=self._couple_wheelset_line,
                admission_control_mode=admission_control_mode, physical_feedback=physical_feedback, dock_policy=dock,
                supply_dispatch_mode=supply_dispatch_mode,
                kitting_mode=self._kitting_mode.value,
                process_topology_mode=self._process_topology_mode,
                wms_inventory_mode=self._wms_inventory_mode,
                asrs_physical_dispatch=self._asrs_physical_dispatch,
                f2_disturbance_profile=self._f2_disturbance_profile,
                release_policy=self._release_policy,
                wip_cap=self._wip_cap,
                on_wheelset_disassembled=self._on_rf_disassembled,
                on_wheelset_outbound_delivered=self._on_rf_outbound_delivered,
                on_wheelset_transport_event=self._on_rf_transport_event,
                on_subline_event=self._on_rf_subline_event,
                on_material_gate=self._on_rf_material_gate,
                on_asrs_event=self._on_rf_asrs_event,
                integrated_config=self._integrated, coupled_wheelset_work_s=wheelset_work,
                hj_coopt=hj_coopt, due_allowance_multiplier=due_allowance_multiplier,
                corridor_capacity_factor=corridor_capacity_factor, corridor_lock_padding_factor=corridor_lock_padding_factor,
                parking_design_fleet_size=parking_design_fleet_size, wagon_due_overrides=wagon_due_overrides,
                wagon_class_overrides=wagon_class_overrides, forced_wheelset_rework=forced_wheelset_rework, causal_rework=causal_rework,
                enable_commitment_preemption=enable_commitment_preemption, commitment_policy=commitment_policy,
                has_pickup_receipt=self._has_rf_pickup_receipt, parking_berth_count=parking_berth_count,
                home_berth_placement=home_berth_placement, enable_pdg_liveness=enable_pdg_liveness,
                traffic_planner_mode=traffic_planner_mode, traffic_audit=traffic_audit, traffic_native=traffic_native,
                preserve_legacy_t0_timing=preserve_legacy_t0_timing,
                enable_online_crc_lns=enable_online_crc_lns, online_crc_lns_config=online_crc_lns_config,
                enable_core_sched_joint=enable_core_sched_joint, core_sched_config=core_sched_config,
                enable_dynamic_recovery=enable_dynamic_recovery, dynamic_recovery_config=dynamic_recovery_config,
                on_material_admission=self._on_rf_material_admission if enable_dynamic_recovery else None,
                authority_level=authority_level, enable_smart_chaining=enable_smart_chaining,
                enable_fixed_layout_convoy=enable_fixed_layout_convoy, enable_a1_traffic_org=enable_a1_traffic_org,
                fixed_layout_contract=fixed_layout_contract,
                enable_corridor_evacuation=enable_corridor_evacuation, v400_flags=v400_flags,
                deterministic_v400_budget=deterministic_v400_budget,
                unified_coord_mode=unified_coord_mode, enable_fast_cvcr_tx=enable_fast_cvcr_tx,
                unified_coord_config=unified_coord_config,
                uok_budget_ms=uok_budget_ms, uok_max_evals=uok_max_evals,
                uok_gamma_hall=uok_gamma_hall, uok_rh_config=uok_rh_config,
                decision_latency_mode=decision_latency_mode,
                decision_latency_s=decision_latency_s,
            )
            if enable_r3_runtime:
                self._r3_runtime = self._engine.attach_r3_runtime(r3_config or R3Config(enabled=True))
                if self._v400_enabled:
                    self._r3_runtime.set_charge_deferral_callback(self._engine.v400_may_defer_charging)
            m_ws = len(self._engine.topology.facilities['wheelset'])
            wl_cap = (self._integrated.bay_capacities_override or {}).get('wheelset', max(whole_line_capacity, m_ws))
            self._wl_active_cap = (max(6, min(24, 3 * wl_cap)) if whole_line_timing_mode == 'realistic_g4'
                                   else max(1, min(2, wl_cap)))
            wl_bin_cap = max(12, 2 * self._wl_active_cap) if whole_line_timing_mode == 'realistic_g4' else 4
            wl_storage_cap = max(1, m_ws) if whole_line_timing_mode == 'realistic_g4' else 1
            wl_carriers = tuple(f'carrier-{i}' for i in range(1, max(wl_cap, 2 * m_ws) + 1))
            self._whole_line = WholeLineAdapter(
                WholeLineRuntime(
                    f'{session_id}:whole-line',
                    capacity=wl_cap, bin_capacity=wl_bin_cap, storage_capacity=wl_storage_cap,
                    carrier_ids=wl_carriers,
                    timeout_s=(3600.0 if whole_line_timing_mode == 'realistic_g4' else 600.0),
                ),
                custody=self._custody, simulate_devices=simulate_whole_line, headway=headway, docking=dock,
            )
            algorithms = (self._engine.provenance, *(provider.provenance for provider in providers))
            if hj_coopt is not None:
                algorithms = tuple(p for p in algorithms if p.layer not in {'L3', 'L4'})
                version = '2.7.0' if any(getattr(hj_coopt, f) for f in (
                    'enable_kit_3h_wip_control', 'enable_cvcr_preempt_gate', 'enable_pdg_recovery',
                    'enable_bottleneck_intervention')) else '2.6.0'
                algorithms += (AlgorithmProvenance('L3', 'HJ_CoOpt', version, 'python', seed=config.seed),)
            if algorithm_registry is not None and not isinstance(algorithm_registry, AlgorithmRegistry):
                algorithms += tuple(algorithm_registry.resolve(scenario=self._scenario, mode=self._mode, seed=config.seed))
        self._algorithms = algorithms
        if frame_retention is not None and frame_retention < 1:
            raise ValueError('Frame retention must be positive')
        self._frame_retention = frame_retention
        self._frames = []
        self._state_revision = 0
        self._publication_revision = 0
        self._latest = self._build_frame(0, 0)

    @classmethod
    def from_preset(
        cls,
        session_id: str,
        scenario: str | ScenarioSpec = 'railway03_slp',
        *,
        preset: str = 'M2-Std',
        journal_path: str | Path | None = None,
        enable_v400: bool = False,
        v400_flags: V400Flags | None = None,
        v400_coupling: Literal['legacy_coupled', 'orthogonal'] | None = None,
        unified_coord_mode: Literal[
            'off', 'order_only', 'match_only', 'joint_no_price', 'dual_priced',
            'camv_action', 'camv_rh', 'm0_bnb', 'm0_bnb_swap', 'ils_rh', 'cpsat_rh',
            'uok_phys', 'uok_hall', 'uok_transport', 'uok_joint', 'uok_cone',
            'multistep_alns', 'multistep_cpsat',
            'uok_rh', 'uok_rh_det', 'uok_rh_no_hall', 'uok_rh_no_val',
            'uok_rh_no_crn', 'uok_rh_lex', 'he2022_ma', 'ren2022_gpso',
        ] | None = None,
        enable_fast_cvcr_tx: bool | None = None,
        unified_coord_config: UnifiedCoordConfig | None = None,
        uok_budget_ms: float | None = None,
        uok_max_evals: int | None = None,
        uok_gamma_hall: float | None = None,
        uok_rh_config: Any = None,
        decision_latency_mode: Literal['zero', 'fixed_s', 'measured_wall'] | None = None,
        decision_latency_s: float | None = None,
        **overrides,
    ) -> 'UnifiedSession':
        """Construct a session from a canonical M2-Lite / M2-Std / M2-Ext operational preset."""
        kw = resolve_preset(preset, overrides)
        if unified_coord_mode is not None:
            kw['unified_coord_mode'] = unified_coord_mode
        else:
            kw.setdefault('unified_coord_mode', 'off')
        if enable_fast_cvcr_tx is not None:
            kw['enable_fast_cvcr_tx'] = enable_fast_cvcr_tx
        else:
            kw.setdefault('enable_fast_cvcr_tx', False)
        if unified_coord_config is not None or 'unified_coord_config' not in kw:
            kw['unified_coord_config'] = unified_coord_config
        if uok_budget_ms is not None:
            kw['uok_budget_ms'] = uok_budget_ms
        if uok_max_evals is not None:
            kw['uok_max_evals'] = uok_max_evals
        if uok_gamma_hall is not None:
            kw['uok_gamma_hall'] = uok_gamma_hall
        if uok_rh_config is not None:
            kw['uok_rh_config'] = uok_rh_config
        if decision_latency_mode is not None:
            kw['decision_latency_mode'] = decision_latency_mode
        if decision_latency_s is not None:
            kw['decision_latency_s'] = decision_latency_s
        if enable_v400:
            kw['enable_v400'] = True
        if v400_flags is not None:
            kw['v400_flags'] = v400_flags
        if v400_coupling is not None:
            kw['v400_coupling'] = v400_coupling
        kw['model_preset'] = preset
        if (preset == 'M2-Ext' or preset.startswith('M2-Ext-')) and kw.get('fixed_layout_contract'):
            from .map_maturity import require_m2_ext_map

            if isinstance(scenario, str):
                scenario = load_scenario(scenario)
            require_m2_ext_map(scenario, kw.get('config', RunConfig()).fleet_size)
        if journal_path is not None:
            kw['journal_path'] = journal_path
        return cls(session_id, scenario, **kw)

    @property
    def wheelset_device_nominal_s(self):
        return sum(self._wheelset_device_work(stage['id']) for stage in FULL_STAGES)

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
    def publication_revision(self) -> int:
        """Strictly monotonic publication epoch that never decreases across restores."""
        with self._writer:
            return self._publication_revision

    def r3_projection(self) -> dict:
        """Return the revision-pinned R3 projection (flag-off sessions report ``enabled=False``)."""
        with self._writer:
            if self._engine is None:
                return {'enabled': False, 'config': R3Config().as_record()}
            return self._engine.r3_projection()

    def unified_coord_telemetry(self) -> dict[str, Any]:
        """Return detached coordination diagnostics for the live simulation."""
        with self._writer:
            if self._engine is None:
                return {'mode': 'off', 'enable_fast_cvcr_tx': False, 'pricing_metrics': {},
                        'metrics': {}, 'tx_stats': {}, 'latencies': {}}
            return self._engine.unified_coord_telemetry()

    def v400_projection(self) -> dict[str, Any]:
        """Return detached JSON data pinned to the committed session revision."""
        with self._writer:
            return {
                'state_revision': self._latest.state_revision,
                'sim_time_s': self._latest.sim_time_s,
                'enabled': self._v400_enabled,
                'config': self._v400_config.as_record(),
                'v400': self._engine.v400_projection() if self._engine is not None else {'enabled': False},
            }

    def v400_config_projection(self) -> dict[str, Any]:
        """Return requested/effective V400 configuration and dependency evidence."""
        with self._writer:
            return {
                'state_revision': self._latest.state_revision,
                'sim_time_s': self._latest.sim_time_s,
                **self._v400_config.as_record(),
            }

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

    @property
    def mes_wms(self) -> MesWmsStore:
        """Return the session's transactional MES/WMS adapter."""
        return self._mes_wms

    @property
    def subline_tracker(self) -> SublineTracker:
        """Return the session's four-subline + ASRS KPI1 tracker."""
        return self._subline_tracker

    def record_mes_workorder(
        self,
        workorder_id: str | None = None,
        *,
        wagon_id: str | None = None,
        job_id: str | None = None,
        priority: str = 'expedited',
        kitting_mode: str | None = None,
        sublines: list[str] | tuple[str, ...] | str | None = None,
        notes: str = '',
        expedite: bool = True,
        message_id: str | None = None,
    ) -> dict:
        """Create or expedite an MES workorder under the session writer lock."""
        with self._writer:
            row = self._mes_wms.create_or_expedite_workorder(
                workorder_id,
                wagon_id=wagon_id,
                job_id=job_id,
                priority=priority,
                kitting_mode=kitting_mode or self._kitting_mode.value,
                sublines=sublines,
                time_s=self._clock.now_s,
                notes=notes,
                expedite=expedite, message_id=message_id,
            )
            if expedite and self._engine is not None and not row.get('idempotent_replay'):
                target_wagon = row.get('wagon_id')
                for j in self._engine.pending.values():
                    if target_wagon is not None and str(j.wagon) == str(target_wagon):
                        j.due_s = min(j.due_s, int(self._clock.now_s) + 1800)
                self._engine.dirty = True
            return row

    def record_wms_transaction(
        self,
        tx_type: str,
        sku: str,
        qty: int | float = 1,
        *,
        subline: str = 'asrs_warehouse',
        workorder_id: str | None = None,
        note: str = '',
        strict: bool = True,
        message_id: str | None = None,
    ) -> dict:
        """Record an auditable WMS inventory transaction under the session writer lock."""
        with self._writer:
            return self._mes_wms.record_transaction(
                tx_type, sku, qty, subline=subline, workorder_id=workorder_id,
                time_s=self._clock.now_s, note=note, strict=strict, message_id=message_id,
            )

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
            workpiece = WorkpieceId(workpiece_id if workpiece_id is not None else job_id)
            if self._couple_wheelset_line and str(workpiece) in {f'WS-W{w}' for w in self._engine.wagons}:
                raise ValueError(f'WholeLine ownership conflict for {workpiece}: the coupled RF aggregate requires the automatic measured infeed handoff; direct admission is forbidden')
            if assigned_unit is None and self._autofeedback:
                assigned_unit = AssignedUnit(UnitId(f'simulated:{workpiece}'))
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
                self._subline_tracker.snapshot(),
                self._mes_wms.snapshot(),
                frozenset(self._ndt_rework_seen),
                frozenset(self._scheduled_wl_cmds),
                frozenset(self._scheduled_replenishments),
                self._strict_replenishment_dispatch_failures,
                dict(self._coupled_in_bays),
            )

    def restore(self, state: SessionCheckpoint, *, advance_revision: bool = False, _rollback: bool = False) -> None:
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
            if _rollback or not advance_revision:
                self._latest = state.latest
                self._state_revision = state.latest.state_revision
                self._frames = list(state.frames)
                if not _rollback:
                    self._publication_revision += 1
            else:
                next_revision = max(self._state_revision, self._latest.state_revision,
                                    state.latest.state_revision) + 1
                next_seq = max(self._latest.frame_seq, state.latest.frame_seq) + 1
                self._latest = replace(state.latest, frame_seq=next_seq, state_revision=next_revision)
                self._state_revision = next_revision
                self._publication_revision += 1
                self._frames = list(state.frames)
                self._frames.append(self._latest)
                if self._frame_retention is not None and len(self._frames) > self._frame_retention:
                    del self._frames[:-self._frame_retention]
            self._cursor, self._evidence = state.replay_cursor, state.evidence
            self._physical_seen = set(state.physical_seen)
            self._coupled_infeed_queue = deepcopy(list(state.coupled_infeed_queue))
            self._coupled_waiting_wagons = list(state.coupled_waiting_wagons)
            self._coupled_certified_pool = list(state.coupled_certified_pool)
            self._coupled_lineage = deepcopy(state.coupled_lineage or {})
            self._coupled_return_wp = dict(state.coupled_return_wp or {})
            self._coupled_in_bays = dict(state.coupled_in_bays or {})
            self._rf_receipt_seq = state.rf_receipt_seq
            self._handoff_delay_s = state.handoff_delay_s
            if state.subline is not None:
                self._subline_tracker.restore(state.subline)
            if state.mes_wms is not None:
                self._mes_wms.restore(state.mes_wms)
                self._ndt_rework_seen = set(state.ndt_rework_seen)
            self._scheduled_wl_cmds = set(state.scheduled_wl_cmds)
            self._scheduled_replenishments = set(state.scheduled_replenishments)
            self._strict_replenishment_dispatch_failures = int(state.strict_replenishment_dispatch_failures)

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
                frame = self._build_frame(self._latest.frame_seq + 1, self._state_revision + 1)
            except Exception:
                self.restore(state, _rollback=True)
                raise
            self._publish(frame)
            return frame

    def inject_urgent(self, pickup=None, dropoff=None, **options):
        """Commit live transport insertion and its resulting frame under one writer."""
        with self._writer:
            if self._engine is None or self._mode is not DataSourceMode.SIMULATION_LIVE:
                raise PermissionError('Urgent insertion requires a live simulation')
            state = self.checkpoint()
            try:
                result = self._engine.inject_urgent(pickup, dropoff, **options)
                if result.get('idempotent_replay'):
                    return result, self._latest
                self._advance(self._clock.now_s)
                frame = self._build_frame(self._latest.frame_seq + 1, self._state_revision + 1)
            except Exception:
                self.restore(state, _rollback=True)
                raise
            self._publish(frame)
            return result, frame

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
                            frame_seq=self._latest.frame_seq + 1, state_revision=self._state_revision + 1,
                            actuation_enabled=False, input_freshness={'availability': 'recorded', 'fresh': None},
                            source_provenance={**source.source_provenance, 'recorded_mode': source.mode.value,
                                               'recorded_session_id': source.session_id, 'recorded_frame_seq': source.frame_seq,
                                               'recorded_revision': source.state_revision})
            self._clock.advance_to(frame.sim_time_s)
            self._cursor += 1
            self._publish(frame)
            return frame

    def _publish(self, frame):
        self._state_revision = max(self._state_revision, frame.state_revision)
        self._publication_revision += 1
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
        expected = serial if self._kitting_mode in {KittingMode.SERIAL_MATCHED, KittingMode.HYBRID_KITTING} else None
        if not self._custody.has_workpiece(wp):
            self._custody.register_workpiece(
                wp, kitting_mode=self._kitting_mode, current_holder=HolderId(facility),
                expected_serial=expected, eligible_family='wheelset', assigned_unit=unit,
            )
        out_job = JobId(f'rf-outbound-W{w}')
        out_rid = ReceiptId(f'rf-mars:{out_job}:0:{ContractStage.TASK_RELEASE.value}')
        if not self._custody.has_receipt(out_rid):
            self._custody.record_receipt(Receipt(
                out_rid, ContractStage.TASK_RELEASE, None, out_job, LineId('rf-mars'), wp, None, 0, now,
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

    def _trigger_replenishment_flow(self, req: dict | None, target_subline: str) -> None:
        if req is None or self._engine is None:
            return
        rep_id = req['replenish_id']
        if rep_id in self._scheduled_replenishments:
            return
        self._scheduled_replenishments.add(rep_id)
        sku = req['sku']
        qty = req['qty']
        if self._asrs_physical_dispatch:
            self._subline_tracker.register_expected_transfer(
                f'bom:rep:{rep_id}', target_subline, 'asrs_replenish', sku,
                self._engine.now, category='asrs_physical',
            )

        self._engine.schedule_delayed(120.0, self._deliver_replenishment, rep_id, sku, qty, target_subline)

    def _deliver_replenishment(self, rep_id, sku, qty, target_subline):
        engine = self._engine
        if engine is None:
            return
        if self._asrs_physical_dispatch:
            job_id = engine.dispatch_asrs_job('asrs_replenish', sku, int(qty), target_subline,
                                              replenish_id=rep_id, message_id=f'replenishment-dispatch:{rep_id}')
            if job_id is not None:
                return
            if self._wms_inventory_mode == 'strict_causal':
                self._strict_replenishment_dispatch_failures += 1
                self.add_alert('STRICT_ASRS_DISPATCH_FAILED',
                               f'Physical ASRS replenishment {rep_id} ({sku}) dispatch unavailable; retaining STOCKOUT_HOLD',
                               replenish_id=rep_id, sku=sku, subline=target_subline)
                if engine.now + 300.0 < engine.config.horizon_s:
                    engine.schedule_delayed(300.0, self._deliver_replenishment, rep_id, sku, qty, target_subline)
                return
        msg = f'replenishment-arrival:{rep_id}'
        if self._mes_wms.has_message('complete_replenishment', msg):
            return
        released = self._mes_wms.complete_replenishment(rep_id, sku, qty, time_s=engine.now,
                                                         subline=target_subline, message_id=msg)
        self._subline_tracker.record_asrs_transfer('consumable', sku, qty, engine.now, subline=target_subline)
        for hold in released:
            engine.release_material_hold(hold['hold_key'])
        for followup in self._mes_wms.pop_followup_replenishments():
            self._trigger_replenishment_flow(followup, followup['subline'])

    _BRANCH_SKUS = {'bogie': ('brake_shoe',), 'bogie_core': ('brake_shoe',), 'wheelset': ('bearing', 'seal')}

    def _on_rf_material_admission(self, wagon, now_s):
        if self._wms_inventory_mode != 'strict_causal':
            return ()
        missing = []
        for branch in ('bogie', 'wheelset'):
            for sku in self._BRANCH_SKUS[branch]:
                shortage, request = self._mes_wms.request_shortage_replenishment(sku, branch, now_s)
                if shortage:
                    missing.append(sku)
                    self._trigger_replenishment_flow(request, branch)
        return tuple(missing)

    def _on_rf_material_gate(self, wagon, stage: str, facility: str, now_s: float) -> bool:
        if self._wms_inventory_mode != 'strict_causal':
            return True
        w = wagon.spec.id
        subline = 'wheelset' if stage == 'wheelset' else 'bogie'
        target_skus = self._BRANCH_SKUS.get(stage, ())
        for sku in target_skus:
            hold_key = f'{stage}:W{w}:{sku}'
            ok, rep_req = self._mes_wms.reserve_or_hold(
                sku, 1, subline=subline, workorder_id=f'WO-{w:04d}', hold_key=hold_key, time_s=now_s,
            )
            if rep_req is not None:
                self._trigger_replenishment_flow(rep_req, subline)
            if not ok:
                # Re-register under engine's stage:W{id} key by storing alias mapping inside engine
                self._mes_wms._stockout_holds[f'{stage}:W{w}'] = self._mes_wms._stockout_holds.pop(hold_key)
                self._mes_wms._stockout_holds[f'{stage}:W{w}']['hold_key'] = f'{stage}:W{w}'
                return False
        return True

    def _on_rf_asrs_event(self, event_kind: str, job, agent, meta: dict, now_s: float) -> None:
        transfer_id = f'asrs:{job.id}'
        subline = meta.get('target_subline', 'asrs_warehouse')
        sku = meta.get('sku', 'consumable_pallet')
        wp = WorkpieceId(f'ASRS-{job.id}')
        job_id = JobId(f'rf-asrs-{job.id}')
        line_id = LineId('rf-asrs')
        rid = lambda st: ReceiptId(f'rf-asrs:{job_id}:0:{st.value}')
        if event_kind == 'released':
            exp_key = (
                f"bom:rep:{meta['replenish_id']}" if meta.get('kind') == 'asrs_replenish' and meta.get('replenish_id')
                else (f"bom:W{meta['wagon_id']}:{meta['kind']}" if meta.get('wagon_id') is not None else None)
            )
            self._subline_tracker.register_required_transfer(
                transfer_id, subline, str(meta.get('kind', 'asrs')), sku, now_s,
                wagon_id=(f"W{meta['wagon_id']}" if meta.get('wagon_id') is not None else None),
                category='asrs_physical',
                expected_key=exp_key,
            )
            if not self._custody.has_workpiece(wp):
                # ASRS supplies and fixtures are tracked by SKU across all wagon kitting modes.
                unit = AssignedUnit(UnitId(f'unit-{wp}'), f'LOT-{sku}', sku, 'lot-asrs')
                self._custody.register_workpiece(
                    wp, kitting_mode=KittingMode.INTERCHANGEABLE_POOL,
                    current_holder=HolderId(meta.get('origin', 'dock_asrs_warehouse')),
                    eligible_family=sku, assigned_unit=unit,
                )
            if not self._custody.has_receipt(rid(ContractStage.TASK_RELEASE)):
                self._custody.record_receipt(Receipt(
                    rid(ContractStage.TASK_RELEASE), ContractStage.TASK_RELEASE,
                    None, job_id, line_id, wp, None, 0, now_s,
                ))
        elif event_kind == 'assigned' and agent is not None:
            cid = CarrierId(f'rf-agv-{agent.id}')
            parent = rid(ContractStage.TASK_RELEASE)
            if self._custody.has_receipt(parent):
                for st in (ContractStage.ROUTE_REQUEST, ContractStage.CLAIM, ContractStage.MOTION_GRANT):
                    rec_id = rid(st)
                    if not self._custody.has_receipt(rec_id):
                        self._custody.record_receipt(Receipt(rec_id, st, parent, job_id, line_id, wp, cid, 0, now_s))
                    parent = rec_id
        elif event_kind == 'picked' and agent is not None:
            cid = CarrierId(f'rf-agv-{agent.id}')
            if self._custody.has_receipt(rid(ContractStage.MOTION_GRANT)) and not self._custody.has_receipt(rid(ContractStage.MOTION_RECEIPT)):
                piece = self._custody.get_workpiece(wp)
                obs = self._next_rf_obs(str(job_id), 'asrs_pickup', line_id=str(line_id), carrier_id=str(cid),
                                        bay_id=job.origin, workpiece_id=wp, unit=piece.assigned_unit, time_s=now_s)
                self._custody.record_receipt(
                    Receipt(rid(ContractStage.MOTION_RECEIPT), ContractStage.MOTION_RECEIPT,
                            rid(ContractStage.MOTION_GRANT), job_id, line_id, wp, cid, 0, now_s),
                    observation=obs, to_holder=HolderId(str(cid)), expected_revision=0,
                )
        elif event_kind == 'delivered' and agent is not None:
            cid = CarrierId(f'rf-agv-{agent.id}')
            if self._custody.has_receipt(rid(ContractStage.MOTION_RECEIPT)) and not self._custody.has_receipt(rid(ContractStage.DELIVERY_RECEIPT)):
                if not self._custody.has_receipt(rid(ContractStage.ROUTE_RECEIPT)):
                    self._custody.record_receipt(Receipt(
                        rid(ContractStage.ROUTE_RECEIPT), ContractStage.ROUTE_RECEIPT,
                        rid(ContractStage.MOTION_RECEIPT), job_id, line_id, wp, cid, 0, now_s,
                    ))
                piece = self._custody.get_workpiece(wp)
                obs = self._next_rf_obs(str(job_id), 'asrs_delivery', line_id=str(line_id), carrier_id=str(cid),
                                        bay_id=job.destination, workpiece_id=wp, unit=piece.assigned_unit, time_s=now_s)
                self._custody.record_receipt(
                    Receipt(rid(ContractStage.DELIVERY_RECEIPT), ContractStage.DELIVERY_RECEIPT,
                            rid(ContractStage.ROUTE_RECEIPT), job_id, line_id, wp, cid, 0, now_s),
                    observation=obs, to_holder=HolderId(job.destination), expected_revision=0,
                )
            if not self._custody.has_receipt(rid(ContractStage.DELIVERY_RECEIPT)):
                return
            exp_key = (
                f"bom:rep:{meta['replenish_id']}" if meta.get('kind') == 'asrs_replenish' and meta.get('replenish_id')
                else (f"bom:W{meta['wagon_id']}:{meta['kind']}" if meta.get('wagon_id') is not None else None)
            )
            self._subline_tracker.record_verified_delivery(
                transfer_id, subline, str(meta.get('kind', 'asrs')), sku,
                str(rid(ContractStage.DELIVERY_RECEIPT)), str(cid), now_s,
                category='asrs_physical', expected_key=exp_key,
            )
            if meta.get('kind') == 'asrs_replenish' and meta.get('replenish_id') and self._engine is not None:
                msg = f"replenishment-arrival:{meta['replenish_id']}"
                if self._mes_wms.has_message('complete_replenishment', msg):
                    return
                released = self._mes_wms.complete_replenishment(
                    meta['replenish_id'], sku, meta.get('qty', 1), time_s=now_s, subline=subline, message_id=msg,
                )
                self._subline_tracker.record_asrs_transfer('consumable', sku, meta.get('qty', 1), now_s, subline=subline)
                for hold in released:
                    self._engine.release_material_hold(hold['hold_key'])
                for followup in self._mes_wms.pop_followup_replenishments():
                    self._trigger_replenishment_flow(followup, followup['subline'])
            elif meta.get('kind') == 'asrs_fixture_return':
                w_meta = meta.get('wagon_id')
                wo_id = (f'WO-{int(w_meta):04d}' if w_meta is not None else None)
                self._mes_wms.record_transaction(
                    'EMPTY_FIXTURE_RETURN', sku, int(meta.get('qty', 1)), subline=subline,
                    workorder_id=wo_id, time_s=now_s, note=f'{subline} pallet arrived at ASRS',
                    strict=(self._wms_inventory_mode == 'strict_causal'),
                    message_id=str(rid(ContractStage.DELIVERY_RECEIPT)),
                )
                if self._wms_inventory_mode == 'strict_causal' and self._engine is not None:
                    for hold in list(self._mes_wms._stockout_holds.values()):
                        if hold['sku'] == sku and hold['released_s'] is None and self._mes_wms._inventory.get(sku, 0) >= hold['qty']:
                            self._mes_wms.record_transaction(
                                'PICK', sku, hold['qty'], subline=hold['subline'],
                                workorder_id=hold['workorder_id'], time_s=now_s,
                                note=f"Release hold {hold['hold_key']} via returned fixture", strict=True,
                            )
                            hold['released_s'] = float(now_s)
                            self._engine.release_material_hold(hold['hold_key'])

    def _on_rf_subline_event(self, event_kind: str, obj, stage_or_agent, facility: str | None, extra, now_s: float) -> None:
        prefix_map = {'bogie': 'BG', 'wheelset': 'WS', 'coupler': 'CP', 'brake_valve': 'BV'}
        fixture_map = {
            'bogie': 'bogie_cradle',
            'wheelset': 'wheelset_saddle',
            'coupler': 'coupler_dual_cradle',
            'brake_valve': 'brake_valve_tray',
        }
        serial_sublines, pooled_sublines = subline_kitting_policy(self._kitting_mode)
        if event_kind == 'disassembled':
            w = obj.spec.id
            self._subline_tracker.record_wagon_disassembly(f'W{w}', now_s)
            self._subline_tracker.register_expected_wagon_bom(
                f'W{w}',
                self._process_topology_mode,
                now_s,
                include_asrs_batch=(self._wms_inventory_mode == 'strict_causal' and self._asrs_physical_dispatch and w % 5 == 0),
                asrs_subline=('bogie' if (w // 5) % 2 == 0 else 'wheelset'),
            )
            if self._wms_inventory_mode == 'strict_causal':
                # Industrial 5-wagon milk-run tote batching prevents ASRS spur saturation while keeping causal stock & custody intact.
                if w % 5 == 0:
                    pallet_sub = 'bogie' if (w // 5) % 2 == 0 else 'wheelset'
                    hold_key = f'pallet:W{w}:{pallet_sub}'
                    self._subline_tracker.record_asrs_transfer('consumable', 'consumable_pallet', 1, now_s, subline=pallet_sub)
                    ok, rep_req = self._mes_wms.reserve_or_hold(
                        'consumable_pallet', 1, subline=pallet_sub, workorder_id=f'WO-{w:04d}', hold_key=hold_key, time_s=now_s,
                    )
                    if rep_req is not None:
                        self._trigger_replenishment_flow(rep_req, pallet_sub)
                    if self._asrs_physical_dispatch and self._engine is not None and ok:
                        self._engine.dispatch_asrs_job('asrs_consumable', 'consumable_pallet', 1, pallet_sub, wagon_id=w)
            else:
                for subline, sku in (('wheelset', 'bearing'), ('wheelset', 'seal'), ('bogie', 'brake_shoe'), ('bogie', 'consumable_pallet')):
                    self._subline_tracker.record_asrs_transfer('consumable', sku, 1, now_s, subline=subline)
                    self._mes_wms.record_transaction('PICK', sku, 1, subline=subline, workorder_id=f'WO-{w:04d}', time_s=now_s, note=f'ASRS pick for W{w}', strict=False)
            if self._couple_wheelset_line:
                for sub in ('bogie', 'coupler', 'brake_valve', 'wheelset'):
                    px = prefix_map[sub]
                    wp = WorkpieceId(f'{px}-W{w}')
                    if not self._custody.has_workpiece(wp):
                        serial = f'SN-W{w}-{px}'
                        expected = serial if sub in serial_sublines else None
                        unit = AssignedUnit(UnitId(f'unit-{wp}'), serial, sub, 'lot-rf')
                        self._custody.register_workpiece(
                            wp, kitting_mode=self._kitting_mode, current_holder=HolderId(facility or 'D_DISASSEMBLY'),
                            expected_serial=expected, eligible_family=sub, assigned_unit=unit,
                        )
                    if sub != 'wheelset':
                        out_job = JobId(f'rf-outbound-{px}-W{w}')
                        rid = ReceiptId(f'rf-mars:{out_job}:0:{ContractStage.TASK_RELEASE.value}')
                        if not self._custody.has_receipt(rid):
                            self._custody.record_receipt(Receipt(rid, ContractStage.TASK_RELEASE, None, out_job, LineId('rf-mars'), wp, None, 0, now_s))
            wo = self._mes_wms.create_or_expedite_workorder(
                f'WO-{w:04d}', wagon_id=str(w), priority='normal', kitting_mode=self._kitting_mode.value,
                sublines=list(prefix_map), time_s=now_s, expedite=False,
            )
            wo['status'] = 'in_progress'
        elif event_kind == 'transport_released':
            job = obj
            w = job.wagon
            if w is None or job.component not in prefix_map:
                return
            sub = job.component
            px = prefix_map[sub]
            canonical_phase = 'outbound' if job.phase in {'outbound', 'nested_outbound'} else 'return'
            cid_label = f'{px}-W{w}'
            self._subline_tracker.register_required_transfer(
                f'cross:{job.id}', sub, canonical_phase, cid_label, now_s, wagon_id=f'W{w}',
                category='cross_line', expected_key=f'bom:W{w}:{sub}:{canonical_phase}',
            )
            if not self._couple_wheelset_line:
                return
            wp = (
                self._coupled_return_wp.get(w, WorkpieceId(f'{px}-W{w}'))
                if sub == 'wheelset' and canonical_phase == 'return'
                else WorkpieceId(f'{px}-W{w}')
            )
            if not self._custody.has_workpiece(wp):
                serial = f'SN-W{w}-{px}'
                expected = serial if sub in serial_sublines else None
                unit = AssignedUnit(UnitId(f'unit-{wp}'), serial, sub, 'lot-rf')
                self._custody.register_workpiece(
                    wp, kitting_mode=self._kitting_mode, current_holder=HolderId(job.origin),
                    expected_serial=expected, eligible_family=sub, assigned_unit=unit,
                )
            job_id = JobId(f'rf-{canonical_phase}-W{w}') if sub == 'wheelset' else JobId(f'rf-{canonical_phase}-{px}-W{w}')
            rid = ReceiptId(f'rf-mars:{job_id}:0:{ContractStage.TASK_RELEASE.value}')
            if not self._custody.has_receipt(rid):
                self._custody.record_receipt(Receipt(rid, ContractStage.TASK_RELEASE, None, job_id, LineId('rf-mars'), wp, None, 0, now_s))
        elif event_kind in {'transport_assigned', 'transport_picked', 'transport_delivered'}:
            job, agent = obj, stage_or_agent
            w = job.wagon
            if w is None or job.component not in prefix_map:
                return
            sub = job.component
            px = prefix_map[sub]
            canonical_phase = 'outbound' if job.phase in {'outbound', 'nested_outbound'} else 'return'
            cid_label = f'{px}-W{w}'
            if event_kind == 'transport_picked':
                if canonical_phase == 'outbound':
                    self._subline_tracker.record_outbound_transfer(sub, cid_label, now_s, agv=True)
                else:
                    self._subline_tracker.record_return_transfer(sub, cid_label, now_s, agv=True)
            if not self._couple_wheelset_line:
                return
            wp = (
                self._coupled_return_wp.get(w, WorkpieceId(f'{px}-W{w}'))
                if sub == 'wheelset' and canonical_phase == 'return'
                else WorkpieceId(f'{px}-W{w}')
            )
            if not self._custody.has_workpiece(wp):
                return
            job_id = JobId(f'rf-{canonical_phase}-W{w}') if sub == 'wheelset' else JobId(f'rf-{canonical_phase}-{px}-W{w}')
            cid = CarrierId(f'rf-agv-{agent.id}')
            line_id = LineId('rf-mars')
            rid = lambda st: ReceiptId(f'rf-mars:{job_id}:0:{st.value}')
            if event_kind == 'transport_assigned':
                parent = rid(ContractStage.TASK_RELEASE)
                if self._custody.has_receipt(parent):
                    for st in (ContractStage.ROUTE_REQUEST, ContractStage.CLAIM, ContractStage.MOTION_GRANT):
                        rec_id = rid(st)
                        if not self._custody.has_receipt(rec_id):
                            self._custody.record_receipt(Receipt(rec_id, st, parent, job_id, line_id, wp, cid, 0, now_s))
                        parent = rec_id
            elif event_kind == 'transport_picked':
                if self._custody.has_receipt(rid(ContractStage.MOTION_GRANT)) and not self._custody.has_receipt(rid(ContractStage.MOTION_RECEIPT)):
                    piece = self._custody.get_workpiece(wp)
                    obs = self._next_rf_obs(str(job_id), 'rf_pickup', carrier_id=str(cid),
                                            bay_id=job.origin, workpiece_id=wp, unit=piece.assigned_unit, time_s=now_s)
                    self._custody.record_receipt(
                        Receipt(rid(ContractStage.MOTION_RECEIPT), ContractStage.MOTION_RECEIPT,
                                rid(ContractStage.MOTION_GRANT), job_id, line_id, wp, cid, 0, now_s),
                        observation=obs, to_holder=HolderId(str(cid)), expected_revision=0,
                    )
            elif event_kind == 'transport_delivered':
                if self._custody.has_receipt(rid(ContractStage.MOTION_RECEIPT)) and not self._custody.has_receipt(rid(ContractStage.DELIVERY_RECEIPT)):
                    if not self._custody.has_receipt(rid(ContractStage.ROUTE_RECEIPT)):
                        self._custody.record_receipt(Receipt(
                            rid(ContractStage.ROUTE_RECEIPT), ContractStage.ROUTE_RECEIPT,
                            rid(ContractStage.MOTION_RECEIPT), job_id, line_id, wp, cid, 0, now_s,
                        ))
                    dest = f'rf-dock:{job.destination}' if canonical_phase == 'outbound' else job.destination
                    piece = self._custody.get_workpiece(wp)
                    obs = self._next_rf_obs(str(job_id), f'rf_{canonical_phase}_delivery', carrier_id=str(cid),
                                            bay_id=job.destination, workpiece_id=wp, unit=piece.assigned_unit, time_s=now_s)
                    self._custody.record_receipt(
                        Receipt(rid(ContractStage.DELIVERY_RECEIPT), ContractStage.DELIVERY_RECEIPT,
                                rid(ContractStage.ROUTE_RECEIPT), job_id, line_id, wp, cid, 0, now_s),
                        observation=obs, to_holder=HolderId(dest), expected_revision=0,
                    )
                if self._custody.has_receipt(rid(ContractStage.DELIVERY_RECEIPT)):
                    self._subline_tracker.record_verified_delivery(
                        f'cross:{job.id}', sub, canonical_phase, cid_label,
                        str(rid(ContractStage.DELIVERY_RECEIPT)), str(cid), now_s,
                        category='cross_line', expected_key=f'bom:W{w}:{sub}:{canonical_phase}',
                    )
        elif event_kind == 'op_completed':
            w = obj.spec.id
            sub = str(stage_or_agent)
            if sub in prefix_map and isinstance(extra, tuple) and len(extra) == 3:
                px = prefix_map[sub]
                op_id, start_s, end_s = extra
                self._subline_tracker.record_operation_interval(
                    sub, f'{px}-W{w}', str(op_id), float(start_s), float(end_s), station_id=facility,
                )
        elif event_kind == 'branch_started':
            w = obj.spec.id
            sub = str(stage_or_agent)
            px = prefix_map.get(sub, 'WS')
            hold_s = extra or 0
            if hold_s > 0:
                self._subline_tracker.record_serial_hold(sub, f'{px}-W{w}', 'serial_match_or_rework', now_s)
                if sub == 'wheelset' and w not in self._ndt_rework_seen and (
                        self._engine.has_class_rework(w, 'wheelset') if self._integrated.class_enabled
                        else (w * 31 + 17 + self._engine.config.seed) % 8 == 0):
                    self._ndt_rework_seen.add(w)
                    self._subline_tracker.record_subline_operation('wheelset', f'WS-W{w}', 'ndt', now_s)
                    self._subline_tracker.record_ndt_rework(f'WS-W{w}', now_s)
            elif sub in pooled_sublines:
                self._subline_tracker.record_pool_substitution(sub, f'{px}-W{w}', f'POOL-{px}-{w}', now_s)
        elif event_kind == 'branch_completed':
            w = obj.spec.id
            sub = str(stage_or_agent)
            if sub not in prefix_map:
                return
            px = prefix_map[sub]
            fixture = fixture_map[sub]
            self._subline_tracker.record_asrs_transfer('empty_fixture_return', fixture, 1, now_s, subline=sub, fixture_sku=fixture)
            self._mes_wms.record_transaction(
                'EMPTY_FIXTURE_RETURN', fixture, 1, subline=sub, workorder_id=f'WO-{w:04d}',
                time_s=now_s, note=f'{sub} empty fixture return', strict=(self._wms_inventory_mode == 'strict_causal'),
            )
            pallet_sub = 'bogie' if (w // 5) % 2 == 0 else 'wheelset'
            if sub == pallet_sub and w % 5 == 0 and self._wms_inventory_mode == 'strict_causal':
                if self._asrs_physical_dispatch and self._engine is not None:
                    self._engine.dispatch_asrs_job('asrs_fixture_return', 'consumable_pallet', 1, sub, wagon_id=w)
                else:
                    self._mes_wms.record_transaction(
                        'EMPTY_FIXTURE_RETURN', 'consumable_pallet', 1, subline=sub, workorder_id=f'WO-{w:04d}',
                        time_s=now_s, note=f'{sub} pallet return', strict=True,
                    )
            if self._couple_wheelset_line:
                wp = WorkpieceId(f'{px}-W{w}')
                ret_job_id = JobId(f'rf-return-W{w}') if sub == 'wheelset' else JobId(f'rf-return-{px}-W{w}')
                rid = ReceiptId(f'rf-mars:{ret_job_id}:0:{ContractStage.TASK_RELEASE.value}')
                if self._custody.has_workpiece(wp) and not self._custody.has_receipt(rid):
                    self._custody.record_receipt(Receipt(rid, ContractStage.TASK_RELEASE, None, ret_job_id, LineId('rf-mars'), wp, None, 0, now_s))
        elif event_kind == 'assembled':
            w = obj.spec.id
            self._subline_tracker.record_wagon_assembly(f'W{w}', now_s)
            self._subline_tracker.record_asrs_transfer('finished_goods_putaway', 'wagon_overhauled', 1, now_s, subline='asrs_warehouse')
            self._mes_wms.record_transaction(
                'PUTAWAY', 'wagon_overhauled', 1, subline='asrs_warehouse', workorder_id=f'WO-{w:04d}',
                time_s=now_s, note=f'wagon W{w} finished putaway', strict=(self._wms_inventory_mode == 'strict_causal'),
            )
            self._mes_wms.mark_workorder_completed(str(w), now_s)

    def _has_rf_pickup_receipt(self, job) -> bool:
        if job.wagon is None:
            return False
        phase = 'outbound' if job.phase in {'outbound', 'nested_outbound'} else 'return'
        suffix = {'bogie': '-BG', 'wheelset': '', 'coupler': '-CP', 'brake_valve': '-BV'}.get(job.component)
        if suffix is None:
            return False
        receipt_id = f'rf-mars:rf-{phase}{suffix}-W{job.wagon}:0:{ContractStage.MOTION_RECEIPT.value}'
        return self._custody.has_receipt(ReceiptId(receipt_id))

    def _rf_custody_job_and_wp(self, job) -> tuple[JobId, WorkpieceId] | tuple[None, None]:
        w = job.wagon
        if w is None:
            return None, None
        canonical_phase = 'outbound' if job.phase in {'outbound', 'nested_outbound'} else 'return'
        job_id = JobId(f'rf-{canonical_phase}-W{w}')
        if canonical_phase == 'outbound':
            return job_id, WorkpieceId(f'WS-W{w}')
        return job_id, self._coupled_return_wp.get(w, WorkpieceId(f'WS-W{w}'))

    def _on_rf_transport_event(self, event_kind: str, job, agent, now: float) -> None:
        job_id, wp = self._rf_custody_job_and_wp(job)
        if job_id is None or not self._custody.has_workpiece(wp):
            return
        canonical_phase = 'outbound' if job.phase in {'outbound', 'nested_outbound'} else 'return'
        cid = CarrierId(f'rf-agv-{agent.id}')
        line_id = LineId('rf-mars')
        rid = lambda st: ReceiptId(f'rf-mars:{job_id}:0:{st.value}')
        if event_kind == 'assigned':
            parent = rid(ContractStage.TASK_RELEASE)
            for st in (ContractStage.ROUTE_REQUEST, ContractStage.CLAIM, ContractStage.MOTION_GRANT):
                if not self._custody.has_receipt(rid(st)):
                    r = Receipt(rid(st), st, parent, job_id, line_id, wp, cid, 0, now)
                    self._custody.record_receipt(r)
                parent = rid(st)
        elif event_kind == 'picked':
            if not self._custody.has_receipt(rid(ContractStage.MOTION_RECEIPT)):
                piece = self._custody.get_workpiece(wp)
                obs = self._next_rf_obs(str(job_id), 'rf_pickup', carrier_id=str(cid),
                                        bay_id=job.origin, workpiece_id=wp, unit=piece.assigned_unit, time_s=now)
                self._custody.record_receipt(
                    Receipt(rid(ContractStage.MOTION_RECEIPT), ContractStage.MOTION_RECEIPT,
                            rid(ContractStage.MOTION_GRANT), job_id, line_id, wp, cid, 0, now),
                    observation=obs, to_holder=HolderId(str(cid)), expected_revision=0,
                )
        elif event_kind == 'delivered':
            if not self._custody.has_receipt(rid(ContractStage.ROUTE_RECEIPT)):
                self._custody.record_receipt(Receipt(
                    rid(ContractStage.ROUTE_RECEIPT), ContractStage.ROUTE_RECEIPT,
                    rid(ContractStage.MOTION_RECEIPT), job_id, line_id, wp, cid, 0, now,
                ))
            if not self._custody.has_receipt(rid(ContractStage.DELIVERY_RECEIPT)):
                dest = f'rf-dock:{job.destination}' if canonical_phase == 'outbound' else job.destination
                piece = self._custody.get_workpiece(wp)
                obs = self._next_rf_obs(str(job_id), f'rf_{canonical_phase}_delivery', carrier_id=str(cid),
                                        bay_id=job.destination, workpiece_id=wp, unit=piece.assigned_unit, time_s=now)
                self._custody.record_receipt(
                    Receipt(rid(ContractStage.DELIVERY_RECEIPT), ContractStage.DELIVERY_RECEIPT,
                            rid(ContractStage.ROUTE_RECEIPT), job_id, line_id, wp, cid, 0, now),
                    observation=obs, to_holder=HolderId(dest), expected_revision=0,
                )
            if canonical_phase == 'return' and str(WorkpieceId(f'WS-W{job.wagon}')) in self._coupled_lineage:
                self._coupled_lineage[f'WS-W{job.wagon}']['return_delivered_s'] = now

    def _on_rf_outbound_delivered(self, wagon, job, agent, now: float) -> None:
        w = wagon.spec.id
        wp = WorkpieceId(f'WS-W{w}')
        unit = self._custody.get_workpiece(wp).assigned_unit
        self._coupled_in_bays[str(wp)] = job.destination
        if str(wp) in self._coupled_lineage:
            self._coupled_lineage[str(wp)]['outbound_delivered_s'] = now
        self._coupled_infeed_queue.append({'wagon_id': w, 'workpiece_id': str(wp), 'unit': unit, 'ready_s': now})

    def _drain_coupled_infeed(self, now: float) -> bool:
        if not self._couple_wheelset_line or self._whole_line is None or not self._coupled_infeed_queue:
            return False
        admitted_any = False
        runtime = self._whole_line.runtime
        active_cap = self._wl_active_cap
        while self._coupled_infeed_queue:
            active_jobs = sum(1 for st in runtime.jobs.values() if st['state'] != 'complete')
            if active_jobs >= active_cap:
                break
            free_infeed = runtime.available_bay('infeed')
            if free_infeed is None:
                break
            index = 0
            joint = self._engine._core_sched_joint
            if len(self._coupled_infeed_queue) > 1 and joint and joint.config.enable_slack_station_v2:
                queue = [self._engine.wagons[item['wagon_id']] for item in self._coupled_infeed_queue]
                index = joint.station_priority(self._engine, queue, 'wheelset')
            elif self._integrated.station_priority_mode != 'fifo' and len(self._coupled_infeed_queue) > 1:
                index = min(range(len(self._coupled_infeed_queue)), key=lambda i: self._engine._station_priority(
                    self._engine.wagons[self._coupled_infeed_queue[i]['wagon_id']], 'wheelset'))
            item = self._coupled_infeed_queue.pop(index)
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

            expected = unit.serial_no if self._kitting_mode in {KittingMode.SERIAL_MATCHED, KittingMode.HYBRID_KITTING} else None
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
            admitted_any = True
        return admitted_any

    def _on_whole_line_wheelset_completed(self, job_id: str, now: float) -> None:
        if not self._couple_wheelset_line or self._engine is None or not job_id.startswith('WS-W'):
            return
        w_finished = int(job_id.removeprefix('WS-W'))
        wp_finished = WorkpieceId(job_id)
        out_unit = self._custody.get_workpiece(wp_finished).assigned_unit
        if self._kitting_mode in {KittingMode.SERIAL_MATCHED, KittingMode.HYBRID_KITTING}:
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

        ret_job = self._engine.complete_coupled_wheelset(
            target_w, now, source_in_bay=self._coupled_in_bays.get(str(return_wp)))
        if ret_job is not None:
            self._coupled_in_bays.pop(str(return_wp), None)
            ret_job_id = JobId(f'rf-return-W{target_w}')
            ret_rid = ReceiptId(f'rf-mars:{ret_job_id}:0:{ContractStage.TASK_RELEASE.value}')
            if not self._custody.has_receipt(ret_rid):
                self._custody.record_receipt(Receipt(
                    ret_rid, ContractStage.TASK_RELEASE, None, ret_job_id, LineId('rf-mars'), return_wp, None, 0, now,
                ))

    def _advance(self, target):
        if self._engine and target > self._engine.config.horizon_s:
            raise ValueError('Target exceeds the engine horizon')
        wl_dirty = True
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
                    wl_dirty = True
                elif event.event_type == 'wheelset_inspection':
                    evidence = event.payload
                    wagon_id = int(str(evidence.job_id).removeprefix('WS-W'))
                    self._engine.reveal_rework(wagon_id, 'wheelset')
                    self._record_wheelset_rework(wagon_id, time)
                    extra = self._engine.wheelset_device_time(wagon_id, 0., magnetic=True)
                    if extra > 0:
                        at = time + extra
                        evidence = replace(evidence, seq=self._clock.next_sequence, sim_time_s=at,
                                           evidence={**evidence.evidence, 'time_s': at})
                        self._clock.schedule(at, 'observe', evidence)
                    else:
                        self._observe(evidence, time)
                        wl_dirty = True
                elif event.event_type == 'observe':
                    self._observe(event.payload, time)
                    wl_dirty = True
                else:
                    raise ValueError(f'Unknown session input {event.event_type}')
            if self._couple_wheelset_line and self._drain_coupled_infeed(time):
                wl_dirty = True
            if self._whole_line is not None and not wl_dirty:
                rt = self._whole_line.runtime
                if rt.in_flight and any(
                    (cmd := rt.commands.get(tok)) is not None
                    and cmd['status'] == 'active'
                    and time - cmd['issued_at'] >= rt.timeout
                    for tok in rt.in_flight.values()
                ):
                    wl_dirty = True
            if self._whole_line and wl_dirty:
                self._dispatch_whole_line(time)
                wl_dirty = False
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

    def _wheelset_device_work(self, stage_key):
        return self._wheelset_device_scale * self._nominal_wheelset_work(stage_key)

    def _nominal_wheelset_work(self, stage_key):
        if self._whole_line_timing_mode != 'realistic_g4':
            return 1.0
        g4_stage_map = {
            'identification': ('identify_open', 2),
            'exterior': ('identify_open', 2),
            'opening': ('prepare_ndt', 2),
            'axle_end': ('prepare_ndt', 2),
            'demount': ('profile_lathe', 2),
            'derust': ('profile_lathe', 2),
            'magnetic': ('ndt', 2),
            'ultrasonic': ('ndt', 2),
            'wiping': ('wipe_grease', 2),
            'greasing': ('wipe_grease', 2),
            'press': ('bearing_press', 1),
            'closing': ('finish', 4),
            'run_in': ('finish', 4),
            'painting': ('finish', 4),
            'storage': ('finish', 4),
        }
        mapping = g4_stage_map.get(stage_key)
        if mapping is None:
            return 15.0
        op_suffix, div = mapping
        dur = self._subline_tracker.operation_duration_s(f'bogie_1_wheelset_1__{op_suffix}', 0.0)
        if dur <= 0.0:
            dur = 300.0 if op_suffix in {'ndt', 'bearing_press', 'profile_lathe'} else 180.0
        return dur / div

    def _record_wheelset_rework(self, wagon_id, time):
        if self._engine.has_class_rework(wagon_id, 'wheelset') and wagon_id not in self._ndt_rework_seen:
            self._ndt_rework_seen.add(wagon_id)
            self._subline_tracker.record_subline_operation('wheelset', f'WS-W{wagon_id}', 'ndt', time)
            self._subline_tracker.record_ndt_rework(f'WS-W{wagon_id}', time)

    def _dispatch_whole_line(self, time):
        rt = self._whole_line.runtime
        has_active_job = any(st['state'] != 'complete' for st in rt.jobs.values())
        if not has_active_job and rt.storage.occupant is None:
            return
        commands = self._whole_line.dispatch(time)
        seen_unloads = set()
        while True:
            unload = self._whole_line.begin_unload(time)
            if not unload or unload['id'] in seen_unloads:
                break
            seen_unloads.add(unload['id'])
            commands.append(unload)
        if not self._autofeedback:
            return
        poses = {p.id: p.target for p in self._whole_line.runtime.places}
        for command in commands:
            cmd_key = f"{command['id']}:{command['attempt']}:{command['state_revision']}"
            if cmd_key in self._scheduled_wl_cmds:
                continue
            self._scheduled_wl_cmds.add(cmd_key)
            target = STORAGE_UNLOAD if command['kind'] == 'unload' else poses[command['stage_id']]
            handling = command['kind'] in {'transfer', 'unload'}
            stage_key = str(command['stage_id']).split(':', 1)[0]
            if handling:
                step_delay = ((10.0 + self._handoff_delay_s) if self._whole_line_timing_mode == 'realistic_g4'
                              else 1.0 + (self._handoff_delay_s if command['kind'] == 'transfer' else 0.0))
            else:
                step_delay = self._wheelset_device_work(stage_key)
            wagon_job = str(command['job_id']).startswith('WS-W') and self._engine is not None
            inspection = False
            if wagon_job and not handling:
                w_num = int(str(command['job_id']).removeprefix('WS-W'))
                magnetic = stage_key == 'magnetic'
                if self._integrated.class_enabled:
                    inspection = magnetic and self._engine._causal_rework
                    needs_rework = not inspection and magnetic and self._engine.has_class_rework(w_num, 'wheelset')
                    step_delay = self._engine.wheelset_device_time(w_num, step_delay, magnetic=magnetic and not inspection)
                else:
                    needs_rework = (self._kitting_mode in {KittingMode.SERIAL_MATCHED, KittingMode.HYBRID_KITTING}
                                    and (w_num * 31 + 17 + self._engine.config.seed) % 8 == 0)
                    if magnetic and needs_rework and w_num not in self._ndt_rework_seen:
                        step_delay += 300.0 if self._engine.config.horizon_s >= 7200 else 30.0
                if magnetic and needs_rework and w_num not in self._ndt_rework_seen:
                    self._ndt_rework_seen.add(w_num)
                    self._subline_tracker.record_subline_operation('wheelset', f'WS-W{w_num}', 'ndt', time)
                    self._subline_tracker.record_ndt_rework(f'WS-W{w_num}', time)
            at = time + step_delay
            self._clock.schedule(at, 'wheelset_inspection' if inspection else 'observe', ObservationEnvelope(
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
            whole_line_timing_mode=self._whole_line_timing_mode,
            process_topology_mode=self._process_topology_mode,
            wms_inventory_mode=self._wms_inventory_mode,
            asrs_physical_dispatch=self._asrs_physical_dispatch,
            f2_disturbance_profile=self._f2_disturbance_profile,
            release_policy=self._release_policy,
            wip_cap=self._wip_cap,
            model_preset=self._model_preset,
            integrated_schedule=asdict(self._integrated),
        )
        if self._v400_enabled:
            provenance.update(v400_enabled=True, v400_flags=self._v400_flags.as_record(),
                              v400_coupling=self._v400_config.coupling_mode)
        kpis, state, freshness = {}, {}, {}
        lines, carriers, stations, custody, receipts, alerts = (), (), (), (), (), ()
        if self._engine is not None:
            rf = self._engine.snapshot()
            for lin in self._coupled_lineage.values():
                w = lin['wagon_id']
                if w in self._engine.wagons:
                    lin['assembly_started_s'] = self._engine.wagons[w].assembly_start_s
            whole = self._whole_line_view()
            subline_summary = self._subline_tracker.to_dict()
            mes_rows = [
                {
                    'workorder_id': f"WO-{w['spec']['id']:04d}",
                    'wagon_id': str(w['spec']['id']),
                    'status': (
                        'completed' if w.get('completed_s') is not None
                        else 'in_progress' if w.get('disassembly_start_s') is not None
                        else 'queued'
                    ),
                }
                for w in rf['wagons']
            ]
            self._mes_wms.sync_from_session(
                mes_rows, time_s=now, kitting_mode=self._kitting_mode.value, subline_summary=subline_summary,
            )
            mes_dict = self._mes_wms.to_dict()
            mes_dict['summary']['strict_replenishment_dispatch_failures'] = self._strict_replenishment_dispatch_failures
            state = dict(
                rf_mars=rf, whole_line=whole, coupled_lineage=plain(self._coupled_lineage),
                subline_kitting=subline_summary, mes_wms=mes_dict,
            )
            freshness = dict(availability='simulated', fresh=True, observed_at_s=now, age_s=0)
            provenance['whole_line_evidence'] = 'simulated_device_effects' if self._autofeedback else 'external_observations'
            provenance['traffic_scenario_id'] = self._engine.topology.name
            provenance['traffic_evidence'] = f'{self._engine.traffic_mode.lower()}_guarded_simulation'
            kpis = dict(
                shift=rf['shift'], safety=rf['safety'], liveness=rf['liveness'], minimum_slack=rf['minimum_slack'],
                subline_kitting=subline_summary,
            )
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
