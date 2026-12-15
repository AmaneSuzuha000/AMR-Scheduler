export type Lang = 'zh' | 'en';

export type DataSourceMode = 'SIMULATION_LIVE' | 'OFFLINE_REPLAY' | 'PHYSICAL_F3_DEFERRED';
export type ConnectionState = 'idle' | 'connecting' | 'connected' | 'stale';
export type SimulatorMode = 'unified' | 'legacy';

export interface NumericLimit {
  minimum: number;
  maximum: number;
}

export interface ProviderMeta {
  provider_id: string;
  layer: string;
  capabilities: string[];
  version?: string;
  backend?: string;
  fallback_reason?: string | null;
  equivalence_tier?: string;
  theorem_applicable?: boolean;
  theorem_scope_note?: string;
}

export type AuthorityLevel = 'A0_FIXED_STRICT' | 'A1_FIXED_TRAFFIC_ORG' | 'A2_LAYOUT_CODESIGN';
export const CORE_MV5_MAPS = ['railway03_slp', 'Workshop-F', 'MAP01_v2', 'wheelset_workshop_v2'] as const;
export const EXECUTION_STRATEGIES = ['standard', 'a0_core_sched', 'a0_convoy', 'a1_traffic_org', 'a2_codesign'] as const;
export type ExecutionStrategy = typeof EXECUTION_STRATEGIES[number];
export type FixedAuthority = Exclude<AuthorityLevel, 'A2_LAYOUT_CODESIGN'>;
export type MapMaturity = `MV${0 | 1 | 2 | 3 | 4 | 5 | 6}`;
export type CustomMapTier = 'NAVIGATION_MAP' | 'FLEET_MAP' | 'PRODUCTION_MAP';
export type ScenarioTier = 'formal_railway' | 'historical_workshop' | 'wheelset_process' | 'micro_benchmark' | 'custom_maps';
export type ChainingMode = 'return_to_parking' | 'continuous_chaining';
export type XY = [number, number];

// Canonical RunRequest option unions (mirror the literals in web/server.py RunRequest).
export type BayCapacityMode = 'b7_single_dock' | 'g4_parallel_bays';
export type FleetModel = 'legacy_nested' | 'non_nested_5class';
export type AdmissionControlMode = 'legacy_fifo' | 'escrow_gated';
export type WholeLineTimingMode = 'fast' | 'realistic_g4';

export interface FixedLayoutFlags {
  enable_smart_chaining: boolean;
  enable_fixed_layout_convoy: boolean;
  enable_a1_traffic_org: boolean;
  fixed_layout_contract: boolean;
}

export interface ScenarioEntry {
  scenario_id: string;
  canonical_id: string;
  tier: ScenarioTier;
  maturity: MapMaturity | null;
  authored_parking_slots: number;
  node_count: number;
  edge_count: number;
  supported_modes: string[];
  gaps: string[];
}

export interface CustomMapInspection {
  accepted: boolean;
  tier: CustomMapTier | null;
  map_id: string | null;
  maturity: MapMaturity | null;
  authored_parking_slots?: number;
  missing_for_fleet: string[];
  missing_for_production: string[];
  unreachable_od_pairs: [string, string][];
  validation_errors: string[];
}

export interface MapGeometry {
  scenario_id: string;
  nodes: { id: string; x: number; y: number }[];
  edges: { id: string; source: string; target: string; centerline?: XY[] | null }[];
}

export interface CapacityBound {
  U1: number;
  U2: number;
  feasible: boolean;
  binding_choke: string | null;
  unreachable_od_pairs: [string, string][];
  assumptions: string[];
}

export interface CapacityResult extends CapacityBound {
  bounds: Record<ChainingMode, CapacityBound>;
  daily_wagon_feasibility: {
    formula: string;
    mu_jobs_per_hour: number;
    shift_hours: number;
    jobs_per_wagon: number | null;
    q_max: number | null;
  };
  applicability_contract: {
    Demand: { profile: string; jobs_per_wagon: number | null };
    Fleet: { size: number; exceeds_authored_parking: boolean };
    Traffic_Rules: { authority_level: FixedAuthority };
    Policy: { family: string; chaining_mode: ChainingMode };
  };
}

export interface ABRoute {
  planner: 'T0_contiguous' | 'T3_ea_cpsipp' | 'T6_sgm_memir';
  feasible: boolean;
  route_nodes: string[];
  polyline_xy: XY[];
  distance_m: number | null;
  travel_time_s: number | null;
  wait_time_s: number | null;
  lock_crossings: number | null;
  detour_ratio: number | null;
  reason: string | null;
}

export interface ABResult {
  results: ABRoute[];
  reachable: boolean;
  hil_boundary: string;
  actuation_enabled: false;
}

export interface ModelPresetMeta {
  id: 'M2-Std' | 'M2-Ext' | 'M2-Lite';
  label_en: string;
  label_zh: string;
  summary: string;
  options?: {
    conflict_lock_mode?: 'boundary' | 'legacy_union';
    bay_capacity_mode?: 'b7_single_dock' | 'g4_parallel_bays';
    fleet_model?: 'legacy_nested' | 'non_nested_5class';
    admission_control_mode?: 'legacy_fifo' | 'escrow_gated';
    dispatch_chaining?: boolean;
    physical_feedback?: boolean;
    kitting_mode?: string;
    whole_line_timing_mode?: 'fast' | 'realistic_g4';
    process_topology_mode?: 'flat_4branch' | 'nested_blocks';
    wms_inventory_mode?: 'legacy_accounting' | 'strict_causal';
    asrs_physical_dispatch?: boolean;
    f2_disturbance_profile?: 'nominal' | 'perturbed';
  };
}

export const CODESIGN_LEVELS = ['L0_frozen', 'L1_dock_decoupled', 'L2_dual_staging', 'L3_twin_arterial'] as const;
export type LayoutVariant = typeof CODESIGN_LEVELS[number];

type CodesignChoke = {
  resource: string;
  minimum_seconds_per_tour: number;
  mu_jobs_per_hour: number | null;
};

export interface CodesignAnalysis {
  scenario_id: string;
  fleet_size: number;
  levels: Record<LayoutVariant, {
    source: 'analytical';
    cycle_rank: number;
    bridges: [string, string][];
    safe_wait_nodes: number;
    validator_valid: boolean;
    validator_errors: string[];
    cut_capacity_ceiling_jobs_per_h: number | null;
    top_chokes: CodesignChoke[];
  }>;
  empirical_w1: {
    source: 'empirical_w1';
    run_id: string;
    planner: string;
    saturated_fleet_size: number;
    saturated_horizon_s: number;
    seeds: number[];
    production_regime: string;
    levels: Partial<Record<LayoutVariant, {
      jobs_per_hour: number;
      mean_traveling: number;
      peak_traveling: number;
      within_3h_from_arrival_ratio: number;
      within_3h_from_disassembly_ratio: number;
    }>>;
  } | null;
  capex: {
    source: 'empirical_w1' | 'analytical';
    capex_budget?: number;
    options: {
      investment: LayoutVariant | 'fleet_plus_20' | 'bogie_bay_plus_1' | 'wheelset_bay_plus_1';
      cost: number;
      pareto_optimal: boolean;
      delta_jobs_per_hour?: number;
      delta_mean_traveling?: number;
      delta_wait_share?: number;
      cut_capacity_ceiling_jobs_per_h?: number | null;
    }[];
  } | null;
}

export type HilDrill = 'nominal' | 'comms_timeout' | 'pose_drift' | 'bridge_crash_restart';
export type HilWorkerMode = 'thread' | 'subprocess';
export type HilAudit = {
  status: 'HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT';
  actuation_enabled: false;
  drill: HilDrill;
  worker_mode: HilWorkerMode;
  transport: 'local_tcp_jsonlines';
  verdict: 'passed' | 'failed';
  pose_samples: number;
  vda_states_received: number;
  nav2_feedback_received: number;
  se2_residual_m: number;
  dock_alignment_m: Partial<Record<'dock_mainline' | 'dock_bogie_sub_line', number>>;
  wms_custody_status: 'IN_TRANSIT' | 'RECEIVED' | null;
  wms_transactions: { wms_status: 'IN_TRANSIT' | 'RECEIVED' }[];
  wms_inventory_movements: { tx_type: 'PICK' | 'PUTAWAY' }[];
  custody: Record<string, string>;
  fault_latches: ('COMMS_TIMEOUT' | 'EXECUTION_DRIFT')[];
  leases_preserved: boolean | null;
  corridor_holds: Record<string, unknown>;
};

export interface HilStatus {
  status: HilAudit['status'];
  actuation_enabled: false;
  drills: HilDrill[];
  latest_audit: HilAudit | null;
  baseline: Pick<HilAudit, 'drill' | 'transport' | 'pose_samples' | 'se2_residual_m'> & { passed: boolean } | null;
}

interface ResearchRunSelection {
  layout_variant?: LayoutVariant;
  enable_online_crc_lns?: boolean;
  enable_dynamic_recovery?: boolean;
}

interface ResearchRunTelemetry extends ResearchRunSelection {
  online_crc_lns_audit?: { enabled: boolean; replans?: number; max_replan_ms?: number };
  dynamic_recovery_audit?: {
    enabled: boolean;
    selective_deferrals?: number;
    healthy_bypasses?: number;
    rework_surge_activations?: number;
  };
}

export interface ResearchRunOptions extends ResearchRunSelection {
  execution_strategy?: ExecutionStrategy;
  enable_core_sched_joint?: boolean;
  core_sched_variant?: 'S1_M1_Governor' | 'S3_M1_M2_M3_Kitting';
  reservation_backend?: 'auto' | 'native' | 'python_fallback';
  release_policy?: string;
  shift_days?: number;
  enable_hj_coopt?: boolean;
  traffic_planner_mode?: string;
  enable_traffic_production_feedback?: boolean;
  repair_class_mix?: string | null;
  work_budget_matched?: boolean;
  station_priority_mode?: string;
  enable_commitment_preemption?: boolean;
  enable_pdg_liveness?: boolean;
  wip_cap?: number;
  f2_disturbance_profile?: 'nominal' | 'perturbed';
  process_topology_mode?: 'flat_4branch' | 'nested_blocks';
  wms_inventory_mode?: 'legacy_accounting' | 'strict_causal';
  asrs_physical_dispatch?: boolean;
  conflict_lock_mode?: 'boundary' | 'legacy_union';
  // Canonical (long-form) equivalents of the /api/demos shorthand flags.
  bay_capacity_mode?: BayCapacityMode;
  fleet_model?: FleetModel;
  admission_control_mode?: AdmissionControlMode;
  whole_line_timing_mode?: WholeLineTimingMode;
  enable_r3_runtime?: boolean;
  //: v400 projection track (M2-Ext-V4). Off by default; the backend forwards it
  //: only to runtimes that declare support, so older runtimes stay compatible.
  enable_v400?: boolean;
}

/**
 * Exact wire shape accepted by `web/server.py::RunRequest` (extra='forbid').
 * Keep in sync with the RunRequest fields in web/server.py.
 */
export interface RunRequestPayload {
  layout?: string;
  n_tasks?: number;
  n_agvs?: number;
  seed?: number;
  aisle_capacity?: number;
  urgent_ratio?: number;
  policy?: string;
  planner?: string;
  allocator?: string;
  max_steps?: number;
  speed?: number;
  mode?: DataSourceMode;
  algorithms?: Record<
    string,
    string | { provider_id?: string | null; version?: string | null; capabilities?: string[] }
  >;
  shift_hours?: 8 | 16 | 20 | 24;
  kitting_mode?: string;
  replay_run_id?: string | null;
  reservation_backend?: 'auto' | 'native' | 'python_fallback';
  conflict_lock_mode?: 'boundary' | 'legacy_union';
  bay_capacity_mode?: BayCapacityMode;
  fleet_model?: FleetModel;
  dispatch_chaining?: boolean;
  admission_control_mode?: AdmissionControlMode;
  physical_feedback?: boolean;
  whole_line_timing_mode?: WholeLineTimingMode;
  process_topology_mode?: 'flat_4branch' | 'nested_blocks';
  wms_inventory_mode?: 'legacy_accounting' | 'strict_causal';
  asrs_physical_dispatch?: boolean;
  f2_disturbance_profile?: 'nominal' | 'perturbed';
  release_policy?: string;
  shift_days?: number;
  enable_hj_coopt?: boolean;
  layout_variant?: LayoutVariant;
  enable_online_crc_lns?: boolean;
  enable_core_sched_joint?: boolean;
  core_sched_variant?: 'S1_M1_Governor' | 'S3_M1_M2_M3_Kitting';
  enable_dynamic_recovery?: boolean;
  traffic_planner_mode?: string;
  enable_traffic_production_feedback?: boolean;
  repair_class_mix?: string | null;
  work_budget_matched?: boolean;
  station_priority_mode?: string;
  enable_commitment_preemption?: boolean;
  enable_pdg_liveness?: boolean;
  enable_r3_runtime?: boolean;
  enable_v400?: boolean;
  wip_cap?: number;
  model_preset?: 'M2-Lite' | 'M2-Std' | 'M2-Ext' | 'M2-Ext-V4' | null;
  execution_strategy?: ExecutionStrategy | null;
  authority_level?: FixedAuthority;
  enable_smart_chaining?: boolean;
  enable_fixed_layout_convoy?: boolean;
  enable_a1_traffic_org?: boolean;
  fixed_layout_contract?: boolean;
}

export interface UrgentOptions {
  component?: string;
  existing_job_id?: number;
  wagon_id?: number;
  allow_preempt_unpicked?: boolean;
}

export interface ResearchKpis extends ResearchRunTelemetry {
  within_3h_from_disassembly_ratio?: number | null;
  mean_turnaround_from_disassembly_s?: number | null;
  within_3h_from_arrival_ratio?: number | null;
  restricted_turnaround_from_arrival_s?: number | null;
  active_concurrent_agvs?: number;
  peak_concurrent_agvs?: number;
  effective_transport_ratio?: number;
  event_time_accounting?: {
    peak_traveling_agvs: number;
    peak_busy_agvs: number;
    waiting_reservation_s: number;
    reservation_wait_share: number;
    selected_plan_incremental_shift_s?: { resource: string; seconds: number }[];
  };
  commitment_audit?: { preempt_attempts: number; preempt_accepted: number; preempt_rollbacks: number; material_preemption_loss: number };
}

export interface ConsoleConfig {
  providers: ProviderMeta[];
  shift_presets: number[];
  kitting_modes: string[];
  model_presets?: ModelPresetMeta[];
  research_release_policies?: string[];
  traffic_planner_modes?: string[];
  codesign_levels?: LayoutVariant[];
  defaults: ResearchRunOptions & {
    shift_hours: number;
    kitting_mode: string;
    n_agvs?: number;
    n_tasks?: number;
  };
  limits: {
    n_agvs: NumericLimit;
    n_tasks: NumericLimit;
    max_steps: NumericLimit;
    speed: NumericLimit;
    seed?: NumericLimit;
    wip_cap?: NumericLimit;
    shift_days?: NumericLimit;
    aisle_capacity?: NumericLimit;
    urgent_ratio?: NumericLimit;
  };
}

export interface MapNode {
  id: string;
  x: number;
  y: number;
  kind: string;
  label?: string;
}

export interface MapEdge {
  id?: string;
  src: string;
  dst: string;
  source?: string;
  target?: string;
  centerline?: [number, number][];
  centerline_m?: [number, number][];
  resource?: string | null;
  physical_path_id?: string | null;
  forward?: boolean | null;
  directed?: boolean;
  two_way?: boolean;
  length?: number;
  length_m?: number;
  width_m?: number;
}

export interface MapArea {
  id?: string;
  kind: string;
  label?: string;
  polygon: [number, number][];
}

export interface MapData {
  layout_variant?: LayoutVariant;
  scenario_id?: string;
  asset_origin?: string;
  asset_sha256?: string | null;
  bounds_m?: [number, number];
  nodes: MapNode[];
  edges: MapEdge[];
  areas?: MapArea[];
  source_paths?: string[];
}

export interface SixGraphAuditReport {
  scenario_id: string;
  valid: boolean;
  asset_origin: string;
  asset_sha256?: string | null;
  errors: string[];
  warnings: string[];
  summary: {
    node_count: number;
    edge_count: number;
    bay_count: number;
    obstacle_count: number;
    clearance_each_side_m?: number | null;
    headway_corridor_count: number;
    exclusive_lock_count: number;
    conflict_pair_count: number;
    per_class_feasibility: Record<
      string,
      {
        feasible_all_docks: boolean;
        reachable_docks: number;
        total_docks: number;
        missing_docks: string[];
      }
    >;
    parking_audit: {
      authored_berths: number;
      requested_fleet: number | null;
      adequate: boolean;
      overflow_vehicles: number;
      duplicate_coordinates: number;
    };
    well_formed: boolean;
    well_formed_violations: string[];
    critical_path_lower_bound_s?: number | null;
  };
}

export interface StationActiveWagonState {
  wagon_id?: string | number;
  wagonId?: string | number;
  id?: string | number;
  wagon?: string | number;
  stage?: string;
  progress?: number | null;
  remaining_s?: number | null;
  remainingS?: number | null;
  start_s?: number | null;
  startS?: number | null;
  end_s?: number | null;
  endS?: number | null;
}

export interface StationState {
  id: string;
  stage?: string;
  queue: Array<string | number>;
  busy_until_s?: number | null;
  /** Concurrent processing slots of this bay, when the runtime reports them. */
  slot_capacity?: number | null;
  /** Wagons currently occupying this bay, when the runtime reports them. */
  active_wagons?: Array<string | number | StationActiveWagonState> | null;
}

export interface AgvState {
  id?: string;
  node?: string;
  pos?: string;
  xy?: [number, number] | null;
  yaw?: number | null;
  state: string;
  task?: string | null;
  path?: string[];
}

export interface ActiveAlgorithmInfo {
  provider_id: string;
  layer: string;
  backend: string;
  version: string;
  fallback_reason?: string | null;
  equivalence_tier?: string;
  theorem_applicable?: boolean;
  theorem_scope_note?: string;
}

export interface QueueSlackEntry {
  wagon_id: string;
  station_id: string;
  bay_id?: string;
  slack_s: number;
}

export interface RfMarsTransport {
  id: number | string;
  component?: string;
  origin?: string;
  destination?: string;
  phase?: string;
  wagon?: number | string;
  agent?: number | string | null;
  released_s?: number | null;
  due_s?: number | null;
  assigned_s?: number | null;
  granted_s?: number | null;
  departed_s?: number | null;
  loading_started_s?: number | null;
  picked_s?: number | null;
  unloading_started_s?: number | null;
  delivered_s?: number | null;
  returned_home_s?: number | null;
}

export interface RfMarsCarrier {
  id: string;
  vehicle_class?: string;
  resource?: string;
  transport_id?: number | string | null;
  node_id?: string;
  source_node_id?: string;
  target_node_id?: string;
  xy?: [number, number] | null;
}

export type RfMarsProcessInterval = [number | string, string, string, number, number];

export interface RfMarsState extends ResearchKpis {
  shift_calendar?: {
    intervals?: [number, number][];
  };
  shift?: {
    working_hours?: number | null;
    in_shift_completions?: number | null;
    throughput_per_working_hour?: number | null;
    utilization?: number | null;
    takt_s_per_wagon?: number | null;
  };
  critical_paths?: Record<string, { lower_bound_s: number }>;
  minimum_slack?: QueueSlackEntry | null;
  queue_slack?: QueueSlackEntry[];
  wagons?: Array<{ id?: string | number; completed_s?: number | null }>;
  carriers?: RfMarsCarrier[];
  reservations?: Record<string, Array<[number, number, string | number]>>;
  transports?: RfMarsTransport[];
  process_intervals?: RfMarsProcessInterval[];
  stations?: StationState[];
  next_event_s?: number | null;
  bottleneck_forecast?: BottleneckForecastData | null;
}

export interface SublineCounts {
  disassembled?: number;
  outbound_agv?: number;
  ops_completed?: number;
  rework_events?: number;
  return_agv?: number;
  assembled?: number;
  serial_holds?: number;
  pool_substitutions?: number;
  asrs_transfers?: number;
  status?: string;
}

export interface SublineKittingState {
  covered_sublines?: string[];
  cross_line_agv_transfers?: number;
  cross_line_manual_transfers?: number;
  cross_line_agv_ratio?: number;
  cross_line_coverage_ratio?: number | null;
  completed_wagon_coverage_ratio?: number | null;
  asrs_physical_coverage_ratio?: number | null;
  operation_interval_count?: number;
  asrs_transactions?: number;
  consumable_transfers?: number;
  empty_fixture_returns?: number;
  finished_goods_putaways?: number;
  rework_events?: number;
  max_rework_visits_observed?: number;
  rework_cap?: number;
  kitting_mode?: string;
  serial_matched_sublines?: string[];
  pooled_sublines?: string[];
  serial_hold_events?: number;
  pool_substitutions?: number;
  sublines?: Record<string, SublineCounts>;
}

export interface MesWorkorderEntry {
  workorder_id: string;
  wagon_id?: string | null;
  job_id?: string | null;
  priority: string;
  status: string;
  kitting_mode?: string;
  expedited?: boolean;
  sublines?: string[];
}

export interface WmsInventoryItem {
  sku: string;
  qty: number;
  location: string;
}

export interface WmsTransactionEntry {
  tx_id: string;
  tx_type: string;
  sku: string;
  qty: number;
  subline?: string;
  workorder_id?: string | null;
  time_s: number;
}

export interface MesWmsState {
  workorders?: MesWorkorderEntry[];
  inventory?: WmsInventoryItem[];
  transactions?: WmsTransactionEntry[];
  summary?: {
    workorder_count?: number;
    expedited_workorder_count?: number;
    sku_count?: number;
    transaction_count?: number;
    stockout_hold_count?: number;
    replenishment_completed_count?: number;
    conservation_ok?: boolean;
  };
}

export interface CorridorWaitNode {
  id: string;
  waiting_s: number;
  intensity: number;
  active_leases?: number;
}

export interface CorridorWaitEdge {
  resource: string;
  src: string;
  dst: string;
  waiting_s: number;
  intensity: number;
  active_leases?: number;
}

export interface CorridorWaitHeatmap {
  nodes: CorridorWaitNode[];
  corridors: CorridorWaitEdge[];
  max_waiting_s: number;
}

export interface SgmMemirTelemetry {
  memir_berth_queries?: number;
  sgm_nonzero_directional_tolls?: number;
  exogenous_release_deposits?: number;
  [key: string]: number | undefined;
}

export interface SgmMemirDiagnostics {
  flow_prior_nodes?: number;
  active_demand_origins?: number;
  empty_detour_cap_s?: number;
  telemetry?: SgmMemirTelemetry;
}

export interface TrafficCounters {
  berth_changes?: number;
  nonzero_dispatch_tolls?: number;
  positive_actual_departure_toll_commits?: number;
  accepted_priced_candidates?: number;
  sgm_deadhead_guard_rejects?: number;
  dispatch_pair_flips?: number;
  distinct_spatial_reroutes?: number;
  [key: string]: number | undefined;
}

export interface FramePayload extends ResearchRunTelemetry {
  core_sched_joint?: { enabled: true; home_dispatch_deferrals: number; wait_share: number; variant: string } | null;
  authority_level?: AuthorityLevel;
  map_maturity?: MapMaturity | null;
  custom_map_sha256?: string;
  fixed_layout_flags?: FixedLayoutFlags;
  hil_boundary?: string;
  session_scope?: 'fleet_probe' | 'unified_runtime' | 'custom_production';
  type?: 'frame' | 'snapshot' | 'status';
  session_id: string;
  run_id?: string;
  frame_seq: number;
  state_revision: number;
  sim_time_s: number;
  step?: number;
  lifecycle: string;
  speed?: number;
  n_agvs?: number;
  n_tasks?: number;
  counts?: Record<string, number>;
  data_source: DataSourceMode;
  actuation_enabled?: boolean;
  snapshot_reset?: boolean;
  input_freshness?: {
    availability?: string;
    age_s?: number | null;
    fresh?: boolean;
  };
  source_provenance?: {
    recorded_frame_seq?: number | null;
    [key: string]: unknown;
  };
  algorithms?: ActiveAlgorithmInfo[];
  stations?: StationState[];
  agvs?: AgvState[];
  traffic_planner_mode?: string;
  hj_effective_flags?: Record<string, boolean>;
  corridor_wait_heatmap?: CorridorWaitHeatmap;
  sgm_memir?: SgmMemirDiagnostics | null;
  traffic_counters?: TrafficCounters | null;
  kpis?: ResearchKpis;
  state?: ResearchRunTelemetry & {
    rf_mars?: RfMarsState;
    whole_line?: Record<string, unknown>;
    subline_kitting?: SublineKittingState;
    mes_wms?: MesWmsState;
    observation?: {
      evidence?: {
        x: number;
        y: number;
        stale?: boolean;
        channel?: string;
      };
    };
  };
}

export interface SessionRunResult {
  session_id: string;
  run_id?: string;
  map: MapData;
  frame: FramePayload;
}

export interface GanttBar {
  job_id: string;
  domain: 'rf_mars' | 'whole_line' | string;
  line_id?: string;
  stage_id?: string;
  carrier_id?: string | null;
  bay_id?: string | null;
  start_s: number;
  end_s: number;
  status: string;
}

export interface GanttProjectionData {
  available: boolean;
  interval_s: [number, number];
  rf_mars_line_ids: string[];
  rf_mars_shared_lanes: Array<{ id: string; label: string }>;
  whole_line_stage_ids: string[];
  production_bars: GanttBar[];
  transport_bars: GanttBar[];
}

export interface CustodyPiece {
  workpiece_id: string;
  kitting_mode: string;
  assigned_serial?: string | null;
  actual_serial?: string | null;
  rejected_serial?: string | null;
  eligible_family?: string | null;
  eligible_lot?: string | null;
  current_holder: string;
  holder_history: string[];
}

export interface TransferReceipt {
  id: string;
  stage: string;
  time_s: number;
  parent_id?: string | null;
}

export interface CustodyProjectionData {
  predecessors: Record<string, string[]>;
  custody: CustodyPiece[];
  receipts: TransferReceipt[];
}

export interface CapexOptionItem {
  capacity?: number | null;
  delta?: number | null;
  bottleneck?: string | null;
  cost?: number | null;
  stage?: string;
}

export interface BottleneckRiskItem {
  resource: string;
  kind: 'station' | 'corridor';
  stage?: string | null;
  risk: number;
  workload_s: number;
  capacity: number;
  queue_depth: number;
}

export interface BottleneckApmStage {
  stage: string;
  state: 'productive' | 'blocked' | 'starved' | 'inactive' | 'unknown';
  active_period_s: number;
  productive_share: number;
  blocked_share: number;
  starved_share: number;
  inactive_share: number;
}

export interface BottleneckForecastData {
  observed_at_s: number;
  state_revision: number;
  active_bottleneck: string | null;
  shifting_candidate: string | null;
  lead_time_estimate_s: number | null;
  confidence: number;
  overall_risk: 'low' | 'elevated' | 'high' | 'critical';
  horizon_900s: BottleneckRiskItem[];
  horizon_1800s: BottleneckRiskItem[];
  apm_stations: BottleneckApmStage[];
  corridor_hotspots: BottleneckRiskItem[];
  reason_codes: string[];
  causal_contract: 'strict_known_at_now';
}

export interface BottleneckProjectionData {
  unavailable_reason?: string | null;
  forecast?: BottleneckForecastData | null;
  baseline?: CapexOptionItem | null;
  comparison?: {
    baseline_capacity?: number;
    bay_addition: CapexOptionItem;
    fleet_only: CapexOptionItem;
  } | null;
  bays: Array<{ id?: string; saturated?: boolean; utilization?: number }>;
}

export interface ProjectionEnvelope<T> {
  session_id: string;
  state_revision: number;
  frame_seq: number;
  data: T;
}
