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
}

export interface ScenarioEntry {
  scenario_id: string;
  metadata_only?: boolean;
  display_name?: string;
  node_count?: number;
  bounds_m?: [number, number];
}

export interface ConsoleConfig {
  providers: ProviderMeta[];
  shift_presets: number[];
  kitting_modes: string[];
  defaults: {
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
  bounds_m?: [number, number];
  nodes: MapNode[];
  edges: MapEdge[];
  areas?: MapArea[];
  source_paths?: string[];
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
}

export interface QueueSlackEntry {
  wagon_id: string;
  station_id: string;
  bay_id?: string;
  slack_s: number;
}

export interface RfMarsState {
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
  state?: {
    rf_mars?: RfMarsState;
    whole_line?: Record<string, unknown>;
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
