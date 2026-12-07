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

export interface ScenarioEntry {
  scenario_id: string;
  metadata_only?: boolean;
  display_name?: string;
  node_count?: number;
  bounds_m?: [number, number];
}

export interface ModelPresetMeta {
  id: 'M2-Std' | 'M2-Ext' | 'M2-Lite';
  label_en: string;
  label_zh: string;
  summary: string;
}

export interface ResearchRunOptions {
  release_policy?: string;
  shift_days?: number;
  enable_hj_coopt?: boolean;
  traffic_planner_mode?: string;
  enable_traffic_production_feedback?: boolean;
  repair_class_mix?: string | null;
  work_budget_matched?: boolean;
  station_priority_mode?: string;
  enable_commitment_preemption?: boolean;
}

export interface UrgentOptions {
  component?: string;
  existing_job_id?: number;
  wagon_id?: number;
  allow_preempt_unpicked?: boolean;
}

export interface ResearchKpis {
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
  src: string;
  dst: string;
  centerline?: [number, number][];
  directed?: boolean;
}

export interface MapArea {
  id?: string;
  kind: string;
  label?: string;
  polygon: [number, number][];
}

export interface MapData {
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

export interface StationState {
  id: string;
  queue: string[];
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
  wagons?: Array<{ id?: string; completed_s?: number | null }>;
  carriers?: Array<{ id: string; transport_id?: string | null }>;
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

export interface FramePayload {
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
  state?: {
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

export interface BottleneckProjectionData {
  unavailable_reason?: string | null;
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
