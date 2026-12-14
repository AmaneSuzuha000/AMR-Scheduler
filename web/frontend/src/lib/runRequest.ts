import type { RunRequestPayload } from './types';

/**
 * Wire-level field names accepted by `web/server.py::RunRequest` (extra='forbid').
 * The legacy simulator path deliberately sends only its historical knobs so the
 * backend does not silently promote the request onto the unified runtime track.
 */
const LEGACY_RUN_FIELDS = [
  'layout',
  'n_agvs',
  'n_tasks',
  'seed',
  'speed',
  'max_steps',
  'planner',
  'allocator',
  'policy',
  'aisle_capacity',
  'urgent_ratio',
] as const satisfies readonly (keyof RunRequestPayload)[];

const UNIFIED_RUN_FIELDS = [
  'layout',
  'n_tasks',
  'n_agvs',
  'seed',
  'aisle_capacity',
  'urgent_ratio',
  'policy',
  'planner',
  'allocator',
  'max_steps',
  'speed',
  'mode',
  'shift_hours',
  'kitting_mode',
  'replay_run_id',
  'reservation_backend',
  'conflict_lock_mode',
  'bay_capacity_mode',
  'fleet_model',
  'dispatch_chaining',
  'admission_control_mode',
  'physical_feedback',
  'whole_line_timing_mode',
  'process_topology_mode',
  'wms_inventory_mode',
  'asrs_physical_dispatch',
  'f2_disturbance_profile',
  'release_policy',
  'shift_days',
  'enable_hj_coopt',
  'layout_variant',
  'enable_online_crc_lns',
  'enable_core_sched_joint',
  'core_sched_variant',
  'enable_dynamic_recovery',
  'traffic_planner_mode',
  'enable_traffic_production_feedback',
  'repair_class_mix',
  'work_budget_matched',
  'station_priority_mode',
  'enable_commitment_preemption',
  'enable_pdg_liveness',
  'enable_r3_runtime',
  'enable_v400',
  'wip_cap',
  'model_preset',
  'execution_strategy',
  'authority_level',
  'enable_smart_chaining',
  'enable_fixed_layout_convoy',
  'enable_a1_traffic_org',
  'fixed_layout_contract',
] as const satisfies readonly (keyof RunRequestPayload)[];

/**
 * `/api/demos` presets emit shorthand booleans alongside full RunRequest fields.
 * They are mapped onto the canonical literals that RunRequest validates.
 */
const SHORTHAND_FLAGS = [
  { flag: 'non_nested_fleet', field: 'fleet_model', value: 'non_nested_5class' },
  { flag: 'g4_parallel_bays', field: 'bay_capacity_mode', value: 'g4_parallel_bays' },
  { flag: 'escrow_gated', field: 'admission_control_mode', value: 'escrow_gated' },
  { flag: 'realistic_g4', field: 'whole_line_timing_mode', value: 'realistic_g4' },
] as const;

export interface RunRequestSource
  extends Omit<
    Partial<RunRequestPayload>,
    'shift_hours' | 'model_preset' | 'execution_strategy' | 'algorithms'
  > {
  layout: string;
  simulator: 'unified' | 'legacy';
  shift_hours?: number;
  model_preset?: string | null;
  execution_strategy?: string | null;
  // Demo-manifest shorthand flags.
  g4_parallel_bays?: boolean;
  non_nested_fleet?: boolean;
  escrow_gated?: boolean;
  realistic_g4?: boolean;
}

// RunRequest declares these as strict integers; HTML number inputs can still
// yield fractional values, so round them instead of failing validation.
const INTEGER_FIELDS = new Set([
  'n_tasks',
  'n_agvs',
  'seed',
  'aisle_capacity',
  'max_steps',
  'shift_days',
  'wip_cap',
]);

function copyDefined(
  target: Record<string, unknown>,
  source: Record<string, unknown>,
  field: string,
): void {
  if (!(field in source)) return;
  let value = source[field];
  if (value === undefined) return;
  if (typeof value === 'number' && !Number.isFinite(value)) return;
  if (typeof value === 'string' && value.trim() === '') return;
  // repair_class_mix is the only RunRequest field that legitimately accepts null.
  if (value === null && field !== 'repair_class_mix') return;
  if (INTEGER_FIELDS.has(field) && typeof value === 'number') {
    value = field === 'seed' ? Math.max(0, Math.round(value)) : Math.round(value);
  }
  target[field] = value;
}

/**
 * Build a RunRequest body from the console form (or a demo preset).
 *
 * Every canonical RunRequest field present on the source is forwarded, so
 * fixed-layout, research, R3 and parallel-bay/fleet options are no longer
 * dropped by the start handler. Shorthand demo flags are translated to their
 * long-form equivalents only when the long-form field is absent.
 */
export function buildRunRequestPayload(
  source: RunRequestSource,
  algorithms: Record<string, string> = {},
): RunRequestPayload {
  const legacy = source.simulator === 'legacy';
  const record = source as unknown as Record<string, unknown>;
  const payload: Record<string, unknown> = {};

  for (const field of legacy ? LEGACY_RUN_FIELDS : UNIFIED_RUN_FIELDS) {
    copyDefined(payload, record, field);
  }

  if (!legacy) {
    if (Object.keys(algorithms).length > 0) {
      payload.algorithms = { ...algorithms };
    }
    for (const { flag, field, value } of SHORTHAND_FLAGS) {
      if (payload[field] === undefined && record[flag] === true) {
        payload[field] = value;
      }
    }
    // 'custom' is a console-only sentinel; RunRequest only accepts real presets.
    if (payload.model_preset === 'custom') delete payload.model_preset;
  }

  return payload as RunRequestPayload;
}
