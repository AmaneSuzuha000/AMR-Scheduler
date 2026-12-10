import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Bug,
  ChevronRight,
  Download,
  FastForward,
  FileJson,
  History,
  Pause,
  Play,
  Radio,
  RotateCcw,
  Send,
  ShieldAlert,
  Sliders,
  Square,
  Zap,
} from 'lucide-react';
import {
  kittingDisplayName,
  scenarioDisplayName,
  trafficPlannerOptionInfo,
  type Dictionary,
} from '../lib/i18n';
import { ieCopy } from '../lib/ie';
import { CODESIGN_LEVELS } from '../lib/types';
import type {
  ConnectionState,
  ConsoleConfig,
  FixedAuthority,
  FixedLayoutFlags,
  FramePayload,
  Lang,
  LayoutVariant,
  MapData,
  MapNode,
  ResearchRunOptions,
  ScenarioEntry,
  ScenarioTier,
  SimulatorMode,
  UrgentOptions,
} from '../lib/types';

export interface RunFormValues extends ResearchRunOptions, Partial<FixedLayoutFlags> {
  authority_level?: FixedAuthority;
  layout: string;
  simulator: SimulatorMode;
  model_preset?: 'custom' | 'M2-Std' | 'M2-Ext' | 'M2-Lite';
  n_agvs: number;
  n_tasks: number;
  shift_hours: number;
  kitting_mode: string;
  speed: number;
  max_steps: number;
  seed?: number;
  g4_parallel_bays?: boolean;
  non_nested_fleet?: boolean;
  dispatch_chaining?: boolean;
  escrow_gated?: boolean;
  physical_feedback?: boolean;
  realistic_g4?: boolean;
  // Legacy simulator-only knobs
  planner?: string;
  allocator?: string;
  policy?: string;
  aisle_capacity?: number;
  urgent_ratio?: number;
}

interface RunControlsPanelProps {
  t: Dictionary;
  lang: Lang;
  config: ConsoleConfig | null;
  scenarios: ScenarioEntry[];
  values: RunFormValues;
  onChangeValues: (patch: Partial<RunFormValues>) => void;
  onLayoutChange: (layout: string, simulator: SimulatorMode, variant?: LayoutVariant) => void;
  onResetDefaults: () => void;
  busy: boolean;
  sessionId: string | null;
  lifecycle: string | null;
  frame: FramePayload | null;
  map: MapData | null;
  hasSimulation: boolean;
  simulationIsLegacy: boolean;
  selectedNode: MapNode | null;
  onStart: () => void;
  onQuickSpeed: (speed: number) => void;
  onReplay: () => void;
  onPhysical: () => void;
  onReturnToSim: () => void;
  onAttachBridge: (host: string, port: number) => void;
  onDetachBridge: () => void;
  onOrderAtNode: () => void;
  onInsertUrgent: (pickup: string, dropoff: string, options?: UrgentOptions) => void;
  onInjectFault?: (
    kind: 'lane_closure' | 'bay_outage' | 'wrong_serial',
    target: string | null,
    durationS: number,
  ) => void;
}

export interface RunActionDockProps {
  t: Dictionary;
  config: ConsoleConfig | null;
  scenarios: ScenarioEntry[];
  values: RunFormValues;
  busy: boolean;
  lifecycle: string | null;
  connection: ConnectionState;
  controlMessage: string;
  onPause: () => void;
  onResume: () => void;
  onStop: () => void;
  onApplySpeed: () => void;
}

const LEGACY_LAYOUTS = new Set(['workshop', 'ring', 'grid', 'hub']);
const SPEED_PRESETS = [
  { value: 10, label: '10×' },
  { value: 30, label: '30×' },
  { value: 60, label: '60×' },
  { value: 180, label: '180×' },
  { value: 0, label: 'MAX' },
] as const;

function computeFleetPresets(scenario: ScenarioEntry | undefined, legacy: boolean): number[] {
  if (legacy) return [2, 4, 6, 12];
  const slots = scenario?.authored_parking_slots ?? 0;
  if (slots <= 0) return [8, 16, 32, 64];
  if (slots <= 4) {
    const set = new Set([1, Math.min(2, slots), slots]);
    return [...set].sort((a, b) => a - b);
  }
  if (slots <= 28) {
    return [...new Set([Math.max(4, Math.round(slots / 3)), Math.round(slots / 2), Math.max(1, slots - 5), slots])]
      .filter((n) => n >= 1 && n <= slots)
      .sort((a, b) => a - b)
      .slice(-4);
  }
  if (slots <= 64) {
    return [12, 24, 36, slots];
  }
  return [16, 32, 64, Math.min(128, slots)];
}

export function computePreflightWarning(
  t: Dictionary,
  values: RunFormValues,
  scenario: ScenarioEntry | undefined,
): string | null {
  const legacy = values.simulator === 'legacy';
  if (legacy) {
    if (values.n_agvs > 12) return t.legacyCapError;
    return null;
  }
  const slots = scenario?.authored_parking_slots ?? 0;
  const isCustom = values.layout.startsWith('custom:');
  if (isCustom && slots > 0 && values.n_agvs > slots) {
    return `${t.berthCapWarn} (${values.n_agvs} > ${slots})`;
  }
  if (values.model_preset === 'M2-Ext' && values.layout_variant === 'L0_frozen') {
    if (scenario?.maturity !== 'MV5') return t.m2ExtMv5Hint;
    if (slots > 0 && values.n_agvs > slots) {
      return `${t.berthCapWarn} (${values.n_agvs} > ${slots})`;
    }
  }
  return null;
}

export function RunActionDock({
  t,
  config,
  scenarios,
  values,
  busy,
  lifecycle,
  connection,
  controlMessage,
  onPause,
  onResume,
  onStop,
  onApplySpeed,
}: RunActionDockProps) {
  const active = lifecycle === 'running' || lifecycle === 'paused';
  const legacy = values.simulator === 'legacy';
  const scenario = scenarios.find((s) => s.scenario_id === values.layout);
  const canLaunch =
    legacy ||
    !values.layout.startsWith('custom:') ||
    Boolean(scenario?.supported_modes.includes('SIMULATION_LIVE'));
  const preflight = computePreflightWarning(t, values, scenario);

  return (
    <div className="shrink-0 border-t border-slate-200 bg-white/96 backdrop-blur-xs px-2.5 pt-2 pb-2.5 shadow-[0_-4px_14px_rgba(15,23,42,0.06)] flex flex-col gap-1.5 z-10">
      {preflight && !controlMessage && (
        <p
          role="note"
          className="px-2 py-1 rounded-md bg-amber-50 border border-amber-200 text-[10.5px] leading-snug text-amber-900 flex items-start gap-1.5"
        >
          <ShieldAlert className="w-3.5 h-3.5 text-amber-600 shrink-0 mt-0.5" />
          <span>{preflight}</span>
        </p>
      )}

      <p
        id="control-error"
        role="status"
        className={`text-[10.5px] leading-snug rounded-md transition ${
          controlMessage
            ? 'px-2 py-1.5 bg-amber-50 border border-amber-300 text-amber-950 flex items-start gap-1.5'
            : 'hidden'
        }`}
      >
        {controlMessage && <AlertTriangle className="w-3.5 h-3.5 text-amber-600 shrink-0 mt-0.5" />}
        <span className="break-words">{controlMessage}</span>
      </p>

      <div className="grid grid-cols-4 gap-1">
        <button
          id="start"
          type="submit"
          form="run-form"
          disabled={busy || !config || !canLaunch}
          className="col-span-4 inline-flex items-center justify-center gap-1.5 py-2 px-3 rounded-lg text-[12px] font-semibold bg-gradient-to-r from-sky-600 to-cyan-600 text-white shadow-sm hover:from-sky-500 hover:to-cyan-500 active:scale-[0.99] disabled:opacity-45 cursor-pointer transition"
        >
          <Play className="w-3.5 h-3.5 fill-current" />
          {t.start}
        </button>

        <button
          id="pause"
          type="button"
          disabled={busy || lifecycle !== 'running'}
          onClick={onPause}
          className="inline-flex items-center justify-center gap-1 py-1 px-1.5 rounded-md text-[10.5px] font-medium bg-white border border-slate-300 text-slate-700 hover:border-amber-500 hover:text-amber-700 hover:bg-amber-50 disabled:opacity-40 cursor-pointer transition"
        >
          <Pause className="w-3 h-3 shrink-0" />
          <span className="truncate">{t.pause}</span>
        </button>

        <button
          id="resume"
          type="button"
          disabled={busy || lifecycle !== 'paused' || connection !== 'connected'}
          onClick={onResume}
          className="inline-flex items-center justify-center gap-1 py-1 px-1.5 rounded-md text-[10.5px] font-medium bg-white border border-slate-300 text-slate-700 hover:border-emerald-500 hover:text-emerald-700 hover:bg-emerald-50 disabled:opacity-40 cursor-pointer transition"
        >
          <RotateCcw className="w-3 h-3 shrink-0" />
          <span className="truncate">{t.resume}</span>
        </button>

        <button
          id="stop"
          type="button"
          disabled={busy || !active}
          onClick={onStop}
          className="inline-flex items-center justify-center gap-1 py-1 px-1.5 rounded-md text-[10.5px] font-medium bg-white border border-slate-300 text-slate-700 hover:border-rose-500 hover:text-rose-700 hover:bg-rose-50 disabled:opacity-40 cursor-pointer transition"
        >
          <Square className="w-3 h-3 shrink-0" />
          <span className="truncate">{t.stop}</span>
        </button>

        <button
          id="apply-speed"
          type="button"
          disabled={busy || !active}
          onClick={onApplySpeed}
          className="inline-flex items-center justify-center gap-1 py-1 px-1.5 rounded-md text-[10.5px] font-medium bg-white border border-slate-300 text-slate-700 hover:border-sky-500 hover:text-sky-700 hover:bg-sky-50 disabled:opacity-40 cursor-pointer transition"
        >
          <FastForward className="w-3 h-3 shrink-0" />
          <span className="truncate">{t.setSpeed}</span>
        </button>
      </div>
    </div>
  );
}

export function RunControlsPanel({
  t,
  lang,
  config,
  scenarios,
  values,
  onChangeValues,
  onLayoutChange,
  onResetDefaults,
  busy,
  sessionId,
  lifecycle,
  frame,
  map,
  hasSimulation,
  simulationIsLegacy,
  selectedNode,
  onStart,
  onQuickSpeed,
  onReplay,
  onPhysical,
  onReturnToSim,
  onAttachBridge,
  onDetachBridge,
  onOrderAtNode,
  onInsertUrgent,
  onInjectFault,
}: RunControlsPanelProps) {
  const [bridgeHost, setBridgeHost] = useState('127.0.0.1');
  const [bridgePort, setBridgePort] = useState(9300);
  const [pickup, setPickup] = useState('');
  const [dropoff, setDropoff] = useState('');
  const [urgent, setUrgent] = useState<UrgentOptions>({});
  const [faultDuration, setFaultDuration] = useState(300);

  const nodes = map?.nodes ?? [];
  useEffect(() => {
    if (!nodes.length) {
      setPickup('');
      setDropoff('');
      return;
    }
    setPickup((prev) => (nodes.some((n) => n.id === prev) ? prev : nodes[0].id));
    setDropoff((prev) =>
      nodes.some((n) => n.id === prev) ? prev : (nodes[1]?.id ?? nodes[0].id),
    );
  }, [nodes]);

  const mode = frame?.data_source;
  const active = lifecycle === 'running' || lifecycle === 'paused';
  const legacy = values.simulator === 'legacy';
  const showTransportOrders = mode === 'SIMULATION_LIVE';
  const showLegacyExport =
    mode === 'SIMULATION_LIVE' &&
    simulationIsLegacy &&
    (lifecycle === 'finished' || lifecycle === 'stopped');
  const showAuditExport = Boolean(sessionId && frame && !simulationIsLegacy);
  const showFaultPanel = Boolean(
    onInjectFault && mode === 'SIMULATION_LIVE' && !simulationIsLegacy,
  );

  const scenario = scenarios.find((s) => s.scenario_id === values.layout);
  const ie = ieCopy(lang);
  const canLaunch =
    legacy ||
    !values.layout.startsWith('custom:') ||
    Boolean(scenario?.supported_modes.includes('SIMULATION_LIVE'));
  const fixedSupported = Boolean(scenario?.supported_modes.includes('fixed_layout_fleet'));
  const fixedDisabled = !fixedSupported || values.layout_variant !== 'L0_frozen';
  const authority = values.authority_level ?? 'A0_FIXED_STRICT';
  const resetFixed = {
    authority_level: 'A0_FIXED_STRICT',
    enable_smart_chaining: false,
    enable_fixed_layout_convoy: false,
    enable_a1_traffic_org: false,
    fixed_layout_contract: false,
  } as const;
  const limits = config?.limits;
  const research = frame?.state?.rf_mars;
  const onlineAudit = frame?.online_crc_lns_audit;
  const recoveryAudit = frame?.dynamic_recovery_audit;
  const allowedWhatIf = values.layout === 'railway03_slp';
  const coreSchedDisabled = !fixedSupported || values.layout_variant !== 'L0_frozen';
  const traffic = research?.event_time_accounting;

  const busiestLocks = useMemo(() => {
    const lockWaits = new Map<string, number>();
    for (const shift of traffic?.selected_plan_incremental_shift_s ?? []) {
      lockWaits.set(shift.resource, (lockWaits.get(shift.resource) ?? 0) + shift.seconds);
    }
    return [...lockWaits]
      .sort(([a, left], [b, right]) => right - left || a.localeCompare(b))
      .slice(0, 6);
  }, [traffic]);

  const percent = (n?: number | null) => (n == null ? '—' : `${(100 * n).toFixed(1)}%`);
  const seconds = (n?: number | null) => (n == null ? '—' : `${n.toFixed(0)} s`);
  const fleetPresets = useMemo(
    () => computeFleetPresets(scenario, legacy),
    [scenario, legacy],
  );

  const isPresetManaged = Boolean(values.model_preset && values.model_preset !== 'custom');
  const activeAdvancedCount = useMemo(() => {
    let count = 0;
    if (values.g4_parallel_bays) count += 1;
    if (values.non_nested_fleet) count += 1;
    if (values.dispatch_chaining) count += 1;
    if (values.escrow_gated) count += 1;
    if (values.physical_feedback) count += 1;
    if (values.realistic_g4) count += 1;
    if (values.asrs_physical_dispatch) count += 1;
    if (values.enable_pdg_liveness) count += 1;
    if (values.f2_disturbance_profile === 'perturbed') count += 1;
    if (values.process_topology_mode === 'nested_blocks') count += 1;
    if (values.wms_inventory_mode === 'strict_causal') count += 1;
    if (values.conflict_lock_mode === 'legacy_union') count += 1;
    if ((values.wip_cap ?? 6) !== 6) count += 1;
    if ((values.release_policy ?? 'static') !== 'static') count += 1;
    if ((values.shift_days ?? 1) > 1) count += 1;
    if (values.repair_class_mix) count += 1;
    if ((values.station_priority_mode ?? 'fifo') !== 'fifo') count += 1;
    if (values.enable_hj_coopt) count += 1;
    if (values.enable_traffic_production_feedback) count += 1;
    if (values.work_budget_matched) count += 1;
    if (values.enable_commitment_preemption) count += 1;
    if (values.reservation_backend && values.reservation_backend !== 'auto') count += 1;
    return count;
  }, [values]);

  const applyModelPreset = (next: 'custom' | 'M2-Std' | 'M2-Ext' | 'M2-Lite') => {
    if (next === 'custom') {
      onChangeValues({
        model_preset: 'custom',
        g4_parallel_bays: false,
        non_nested_fleet: false,
        dispatch_chaining: false,
        escrow_gated: false,
        physical_feedback: false,
        realistic_g4: false,
        process_topology_mode: 'flat_4branch',
        wms_inventory_mode: 'legacy_accounting',
        asrs_physical_dispatch: false,
        conflict_lock_mode: 'boundary',
      });
      return;
    }
    const meta = config?.model_presets?.find((p) => p.id === next);
    const opt = meta?.options;
    onChangeValues({
      model_preset: next,
      kitting_mode: opt?.kitting_mode ?? 'HYBRID_KITTING',
      g4_parallel_bays: (opt?.bay_capacity_mode ?? 'g4_parallel_bays') === 'g4_parallel_bays',
      non_nested_fleet: (opt?.fleet_model ?? 'non_nested_5class') === 'non_nested_5class',
      dispatch_chaining: opt?.dispatch_chaining ?? true,
      escrow_gated: (opt?.admission_control_mode ?? 'escrow_gated') === 'escrow_gated',
      physical_feedback: opt?.physical_feedback ?? true,
      realistic_g4: (opt?.whole_line_timing_mode ?? 'realistic_g4') === 'realistic_g4',
      process_topology_mode:
        opt?.process_topology_mode ?? (next === 'M2-Ext' ? 'nested_blocks' : 'flat_4branch'),
      wms_inventory_mode:
        opt?.wms_inventory_mode ?? (next === 'M2-Lite' ? 'legacy_accounting' : 'strict_causal'),
      asrs_physical_dispatch: opt?.asrs_physical_dispatch ?? next !== 'M2-Lite',
      conflict_lock_mode: opt?.conflict_lock_mode ?? 'boundary',
      f2_disturbance_profile: opt?.f2_disturbance_profile ?? 'nominal',
    });
  };

  // Editing any physics/WMS switch under a managed preset transitions cleanly to 'custom'
  const patchPhysics = (patch: Partial<RunFormValues>) => {
    onChangeValues({
      ...patch,
      ...(isPresetManaged ? { model_preset: 'custom' as const } : {}),
    });
  };

  const handleSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    onStart();
  };

  const activeTrafficMode = values.traffic_planner_mode ?? 'T0_contiguous';
  const selectedTrafficInfo = trafficPlannerOptionInfo(activeTrafficMode, lang);
  const trafficModes = config?.traffic_planner_modes ?? [
    'T0_contiguous',
    'T1_path_berth',
    'T2_segmented_buffer',
    'T3_ea_cpsipp',
    'T4_meso_cpsipp',
    'T5_closed_loop',
    'T6_sgm_memir',
  ];

  return (
    <section
      id="run-controls"
      aria-labelledby="run-title"
      className="flex flex-col gap-2.5"
    >
      {/* Header strip */}
      <div className="flex items-center justify-between gap-2 px-0.5">
        <div className="flex items-center gap-1.5 min-w-0">
          <Sliders className="w-3.5 h-3.5 text-sky-600 shrink-0" />
          <h2
            id="run-title"
            className="text-[11.5px] font-bold tracking-wide text-slate-800 uppercase truncate"
          >
            {t.runControlsTitle}
          </h2>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={onResetDefaults}
            disabled={busy}
            title={t.resetDefaultsBtn}
            className="px-1.5 py-0.5 rounded text-[10px] font-medium text-slate-500 hover:text-sky-700 hover:bg-sky-50 border border-transparent hover:border-sky-200 transition cursor-pointer"
          >
            {t.resetDefaultsBtn}
          </button>
          <span className="text-[9.5px] font-mono-num font-bold px-1.5 py-0.5 rounded bg-sky-50 text-sky-700 border border-sky-200">
            {legacy ? 'LEGACY' : 'RF-MARS'}
          </span>
        </div>
      </div>

      <form id="run-form" onSubmit={handleSubmit} className="flex flex-col gap-2.5">
        {/* CARD 1: Core Scenario & Baseline Setup */}
        <div className="rounded-xl border border-slate-200/90 border-t-2 border-t-sky-500 bg-white p-2.5 flex flex-col gap-2 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[10.5px] font-bold tracking-wide text-slate-700 uppercase">
              {t.secCoreSetup}
            </span>
            {scenario && !legacy && (
              <span className="text-[9.5px] font-mono-num text-slate-500">
                {scenario.maturity ?? '—'} · {scenario.authored_parking_slots} {t.maps.slots}
              </span>
            )}
          </div>

          {/* Scenario selector */}
          <label id="layout-field" className="flex flex-col gap-0.5">
            <span className="text-[10.5px] font-medium text-slate-600">{t.layoutLabel}</span>
            <select
              id="fLayout"
              aria-label={t.layoutLabel}
              required
              value={values.layout}
              onChange={(e) => {
                const nextLayout = e.target.value;
                const isRailway = nextLayout.startsWith('railway');
                const variant = nextLayout === 'railway03_slp' ? values.layout_variant : 'L0_frozen';
                const entry = scenarios.find((item) => item.scenario_id === nextLayout);
                const nextFixedOk = Boolean(entry?.supported_modes.includes('fixed_layout_fleet'));
                const isCustom = nextLayout.startsWith('custom:');
                const nextPreset = isCustom
                  ? 'custom'
                  : isRailway
                    ? 'M2-Std'
                    : values.model_preset === 'M2-Ext' && entry?.maturity !== 'MV5'
                      ? 'custom'
                      : values.model_preset;
                onChangeValues({
                  ...resetFixed,
                  layout: nextLayout,
                  layout_variant: variant,
                  reservation_backend: 'auto',
                  enable_core_sched_joint: nextFixedOk ? values.enable_core_sched_joint : false,
                  ...(isCustom
                    ? {
                        model_preset: 'custom',
                        physical_feedback: false,
                        n_agvs: Math.max(1, Math.min(values.n_agvs, entry?.authored_parking_slots ?? 1)),
                      }
                    : isRailway
                      ? {
                          model_preset: 'M2-Std',
                          kitting_mode: 'HYBRID_KITTING',
                          g4_parallel_bays: true,
                          non_nested_fleet: true,
                          dispatch_chaining: true,
                          escrow_gated: true,
                          physical_feedback: true,
                          realistic_g4: true,
                          process_topology_mode: 'flat_4branch',
                          wms_inventory_mode: 'strict_causal',
                          asrs_physical_dispatch: true,
                        }
                      : { model_preset: nextPreset }),
                });
                onLayoutChange(nextLayout, values.simulator, variant);
              }}
              className="scada-input px-2 py-1.5 text-[11.5px] font-mono-num"
            >
              {legacy && <option value="workshop">{scenarioDisplayName('workshop', lang)}</option>}
              {scenarios.length === 0 && !legacy && <option value="MAP01_v2">MAP01_v2</option>}
              {(Object.entries(t.maps.scenarioTiers) as [ScenarioTier, string][]).map(
                ([tier, name]) => {
                  const group = scenarios.filter(
                    (s) => s.tier === tier && (!legacy || LEGACY_LAYOUTS.has(s.scenario_id)),
                  );
                  return group.length ? (
                    <optgroup key={tier} label={name}>
                      {group.map((sc) => (
                        <option key={sc.scenario_id} value={sc.scenario_id}>
                          {`${scenarioDisplayName(sc.scenario_id, lang)} · ${sc.maturity ?? '—'} · ${sc.authored_parking_slots} ${t.maps.slots}`}
                        </option>
                      ))}
                    </optgroup>
                  ) : null;
                },
              )}
            </select>
          </label>

          {/* Model Preset + Simulator Mode side-by-side */}
          <div className={`grid gap-1.5 ${legacy ? 'grid-cols-1' : 'grid-cols-[minmax(0,1.25fr)_minmax(0,0.85fr)]'}`}>
            {!legacy && (
              <label className="flex flex-col gap-0.5 min-w-0">
                <span className="text-[10.5px] font-medium text-slate-600 truncate">
                  {t.modelPresetLabel}
                </span>
                <select
                  id="model-preset"
                  aria-label={t.modelPresetLabel}
                  value={values.model_preset ?? 'custom'}
                  disabled={
                    values.layout.startsWith('custom:') &&
                    !scenario?.supported_modes.includes('M2-Std')
                  }
                  onChange={(e) =>
                    applyModelPreset(
                      e.target.value as 'custom' | 'M2-Std' | 'M2-Ext' | 'M2-Lite',
                    )
                  }
                  className="scada-input px-2 py-1 text-[11px] font-mono-num min-w-0"
                >
                  <option value="custom">{t.modelPresetCustom}</option>
                  {(
                    config?.model_presets ?? [
                      { id: 'M2-Std', label_zh: 'M2-Std（正式默认验收基准）', label_en: 'M2-Std (Canonical Default)', summary: '' },
                      { id: 'M2-Ext', label_zh: 'M2-Ext（嵌套转向架-轮轴研究）', label_en: 'M2-Ext (Nested Research)', summary: '' },
                      { id: 'M2-Lite', label_zh: 'M2-Lite（轻量历史回归）', label_en: 'M2-Lite (Legacy WMS)', summary: '' },
                    ]
                  ).map((p) => {
                    const disabledPreset =
                      (values.layout.startsWith('custom:') && !scenario?.supported_modes.includes(p.id)) ||
                      (p.id === 'M2-Ext' &&
                        values.layout_variant === 'L0_frozen' &&
                        scenario != null &&
                        scenario.maturity !== 'MV5');
                    return (
                      <option key={p.id} value={p.id} disabled={disabledPreset}>
                        {lang === 'zh' ? p.label_zh : p.label_en}
                      </option>
                    );
                  })}
                </select>
              </label>
            )}

            <label className="flex flex-col gap-0.5 min-w-0">
              <span className="text-[10.5px] font-medium text-slate-600 truncate">
                {t.simulatorLabel}
              </span>
              <select
                id="simulator"
                aria-label={t.simulatorLabel}
                value={values.simulator}
                onChange={(e) => {
                  const nextSim = e.target.value as SimulatorMode;
                  const nextLayout =
                    nextSim === 'legacy' && !LEGACY_LAYOUTS.has(values.layout)
                      ? 'workshop'
                      : nextSim === 'unified' && values.layout === 'workshop'
                        ? 'MAP01_v2'
                        : values.layout;
                  const variant = nextSim === 'legacy' ? 'L0_frozen' : values.layout_variant;
                  onChangeValues({
                    ...resetFixed,
                    simulator: nextSim,
                    layout: nextLayout,
                    layout_variant: variant,
                    reservation_backend: 'auto',
                  });
                  onLayoutChange(nextLayout, nextSim, variant);
                }}
                className="scada-input px-2 py-1 text-[11px] min-w-0"
              >
                <option value="unified">{t.simUnified}</option>
                <option value="legacy">{t.simLegacy}</option>
              </select>
            </label>
          </div>

          {!canLaunch && (
            <p role="status" className="text-[10.5px] text-amber-800 bg-amber-50 border border-amber-200 rounded px-2 py-1">
              {t.maps.noSession}
            </p>
          )}
          {canLaunch &&
            values.layout.startsWith('custom:') &&
            !scenario?.supported_modes.includes('M2-Std') && (
              <p className="text-[10.5px] text-sky-800 bg-sky-50 border border-sky-200 rounded px-2 py-1">
                {t.maps.fleetProbe}
              </p>
            )}

          {/* Fleet size + Wagons/tasks */}
          <div className="grid grid-cols-2 gap-1.5">
            <label className="flex flex-col gap-0.5">
              <span className="text-[10.5px] font-medium text-slate-600">{t.agvsLabel}</span>
              <input
                id="n_agvs"
                type="number"
                aria-label={t.agvsLabel}
                min={limits?.n_agvs.minimum ?? 1}
                max={limits?.n_agvs.maximum ?? 200}
                step={1}
                required
                value={Number.isFinite(values.n_agvs) ? values.n_agvs : ''}
                onChange={(e) => onChangeValues({ n_agvs: e.target.valueAsNumber })}
                className="scada-input px-2 py-1 text-[11.5px] font-mono-num"
              />
            </label>

            <label className="flex flex-col gap-0.5">
              <span className="text-[10.5px] font-medium text-slate-600">{t.wagonsTasksLabel}</span>
              <input
                id="n_tasks"
                type="number"
                aria-label={t.wagonsTasksLabel}
                min={limits?.n_tasks.minimum ?? 1}
                max={limits?.n_tasks.maximum ?? 300}
                step={1}
                required
                value={Number.isFinite(values.n_tasks) ? values.n_tasks : ''}
                onChange={(e) => onChangeValues({ n_tasks: e.target.valueAsNumber })}
                className="scada-input px-2 py-1 text-[11.5px] font-mono-num"
              />
            </label>
          </div>

          {/* Map-aware Fleet quick-preset pills */}
          <div className="flex items-center gap-1">
            {fleetPresets.map((n) => (
              <button
                key={n}
                type="button"
                onClick={() => onChangeValues({ n_agvs: n })}
                className={`flex-1 py-0.5 rounded text-[10px] font-mono-num border transition cursor-pointer ${
                  values.n_agvs === n
                    ? 'bg-sky-50 border-sky-400 text-sky-800 font-bold'
                    : 'bg-slate-50 border-slate-200 text-slate-600 hover:text-slate-900 hover:border-slate-300'
                }`}
              >
                {n}
              </button>
            ))}
          </div>

          {/* Shift + Kitting (unified) */}
          {!legacy && (
            <div className="grid grid-cols-[72px_minmax(0,1fr)] gap-1.5">
              <label className="flex flex-col gap-0.5">
                <span className="text-[10.5px] font-medium text-slate-600">{t.shiftPresetLabel}</span>
                <select
                  id="shift-hours"
                  aria-label={t.shiftPresetLabel}
                  required
                  value={values.shift_hours}
                  onChange={(e) => onChangeValues({ shift_hours: Number(e.target.value) })}
                  className="scada-input px-1.5 py-1 text-[11.5px] font-mono-num"
                >
                  {(config?.shift_presets ?? [8, 16, 20, 24]).map((h) => (
                    <option key={h} value={h}>
                      {h}h
                    </option>
                  ))}
                </select>
              </label>

              <label className="flex flex-col gap-0.5 min-w-0">
                <span className="text-[10.5px] font-medium text-slate-600">{t.kittingLabel}</span>
                <select
                  id="kitting-mode"
                  aria-label={t.kittingLabel}
                  required
                  value={values.kitting_mode}
                  onChange={(e) => onChangeValues({ kitting_mode: e.target.value })}
                  className="scada-input px-2 py-1 text-[11px] font-mono-num min-w-0"
                >
                  {(config?.kitting_modes ?? ['SERIAL_MATCHED', 'INTERCHANGEABLE_POOL']).map(
                    (m) => (
                      <option key={m} value={m}>
                        {kittingDisplayName(m, lang)}
                      </option>
                    ),
                  )}
                </select>
              </label>
            </div>
          )}

          {/* Speed + Horizon + Seed */}
          <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)_64px] gap-1.5">
            <label className="flex flex-col gap-0.5 min-w-0">
              <span className="text-[10.5px] font-medium text-slate-600 truncate">
                {t.speedLabel}
              </span>
              <input
                id="speed"
                type="number"
                aria-label={t.speedLabel}
                min={limits?.speed.minimum ?? 0}
                max={limits?.speed.maximum ?? 50000}
                step="any"
                required
                value={Number.isFinite(values.speed) ? values.speed : ''}
                onChange={(e) => onChangeValues({ speed: e.target.valueAsNumber })}
                className="scada-input px-1.5 py-1 text-[11.5px] font-mono-num min-w-0"
              />
            </label>

            <label className="flex flex-col gap-0.5 min-w-0">
              <span className="text-[10.5px] font-medium text-slate-600 truncate">
                {t.horizonLabel}
              </span>
              <input
                id="max_steps"
                type="number"
                aria-label={t.horizonLabel}
                min={limits?.max_steps.minimum ?? 100}
                max={limits?.max_steps.maximum ?? 400000}
                step={1}
                required
                value={Number.isFinite(values.max_steps) ? values.max_steps : ''}
                onChange={(e) => onChangeValues({ max_steps: e.target.valueAsNumber })}
                className="scada-input px-1.5 py-1 text-[11.5px] font-mono-num min-w-0"
              />
            </label>

            <label className="flex flex-col gap-0.5 min-w-0">
              <span className="text-[10.5px] font-medium text-slate-600 truncate">
                {t.seedLabel}
              </span>
              <input
                id="seed"
                type="number"
                aria-label={t.seedLabel}
                min={limits?.seed?.minimum ?? 0}
                max={limits?.seed?.maximum ?? 99999}
                step={1}
                value={Number.isFinite(values.seed ?? 0) ? (values.seed ?? 0) : ''}
                onChange={(e) =>
                  onChangeValues({
                    seed: Number.isFinite(e.target.valueAsNumber) ? e.target.valueAsNumber : 0,
                  })
                }
                className="scada-input px-1.5 py-1 text-[11.5px] font-mono-num min-w-0"
              />
            </label>
          </div>

          {/* 1-click Speed Preset Pills (live-applicable while running) */}
          <div className="flex items-center gap-1" aria-label={t.speedQuickLabel}>
            {SPEED_PRESETS.map((sp) => (
              <button
                key={sp.value}
                type="button"
                onClick={() => onQuickSpeed(sp.value)}
                className={`flex-1 py-0.5 rounded text-[10px] font-mono-num border transition cursor-pointer ${
                  values.speed === sp.value
                    ? 'bg-cyan-50 border-cyan-400 text-cyan-800 font-bold'
                    : 'bg-slate-50 border-slate-200 text-slate-600 hover:text-slate-900 hover:border-slate-300'
                }`}
              >
                {sp.value === 0 ? t.speedMax : sp.label}
              </button>
            ))}
          </div>

          {/* Legacy-only discrete simulator options */}
          {legacy && (
            <div className="grid grid-cols-2 gap-1.5 pt-1.5 border-t border-slate-100">
              <label className="flex flex-col gap-0.5">
                <span className="text-[10.5px] font-medium text-slate-600">{t.legacyPlannerLabel}</span>
                <select
                  id="legacy-planner"
                  aria-label={t.legacyPlannerLabel}
                  value={values.planner ?? 'static'}
                  onChange={(e) => onChangeValues({ planner: e.target.value })}
                  className="scada-input px-1.5 py-1 text-[11px] font-mono-num"
                >
                  <option value="static">static (Dijkstra)</option>
                  <option value="spacetime">spacetime (A*)</option>
                </select>
              </label>
              <label className="flex flex-col gap-0.5">
                <span className="text-[10.5px] font-medium text-slate-600">{t.legacyAllocatorLabel}</span>
                <select
                  id="legacy-allocator"
                  aria-label={t.legacyAllocatorLabel}
                  value={values.allocator ?? 'greedy'}
                  onChange={(e) => onChangeValues({ allocator: e.target.value })}
                  className="scada-input px-1.5 py-1 text-[11px] font-mono-num"
                >
                  <option value="greedy">greedy</option>
                  <option value="nearest">nearest</option>
                  <option value="fifo">fifo</option>
                </select>
              </label>
              <label className="flex flex-col gap-0.5 col-span-2">
                <span className="text-[10.5px] font-medium text-slate-600">{t.legacyPolicyLabel}</span>
                <select
                  id="legacy-policy"
                  aria-label={t.legacyPolicyLabel}
                  value={values.policy ?? 'preempt_unpicked'}
                  onChange={(e) => onChangeValues({ policy: e.target.value })}
                  className="scada-input px-1.5 py-1 text-[11px] font-mono-num"
                >
                  <option value="preempt_unpicked">preempt_unpicked</option>
                  <option value="preempt_any">preempt_any</option>
                  <option value="none">none</option>
                </select>
              </label>
              <label className="flex flex-col gap-0.5">
                <span className="text-[10.5px] font-medium text-slate-600">{t.legacyAisleCapLabel}</span>
                <input
                  id="legacy-aisle-cap"
                  type="number"
                  min={limits?.aisle_capacity?.minimum ?? 1}
                  max={limits?.aisle_capacity?.maximum ?? 4}
                  step={1}
                  value={values.aisle_capacity ?? 2}
                  onChange={(e) => onChangeValues({ aisle_capacity: e.target.valueAsNumber || 2 })}
                  className="scada-input px-1.5 py-1 text-[11px] font-mono-num"
                />
              </label>
              <label className="flex flex-col gap-0.5">
                <span className="text-[10.5px] font-medium text-slate-600">{t.legacyUrgentRatioLabel}</span>
                <input
                  id="legacy-urgent-ratio"
                  type="number"
                  min={0}
                  max={1}
                  step={0.05}
                  value={values.urgent_ratio ?? 0.15}
                  onChange={(e) =>
                    onChangeValues({
                      urgent_ratio: Number.isFinite(e.target.valueAsNumber)
                        ? e.target.valueAsNumber
                        : 0.15,
                    })
                  }
                  className="scada-input px-1.5 py-1 text-[11px] font-mono-num"
                />
              </label>
            </div>
          )}
        </div>

        {/* CARD 2: Traffic Planner, Track A Authority & Co-Design (Unified only, compact) */}
        {!legacy && (
          <div className="rounded-xl border border-slate-200/90 bg-white p-2.5 flex flex-col gap-2 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[10.5px] font-bold tracking-wide text-slate-700 uppercase">
                {t.secTrafficAuthority}
              </span>
              {activeTrafficMode === 'T6_sgm_memir' && (
                <span className="px-1.5 py-0 rounded text-[9px] font-mono-num font-bold bg-indigo-50 text-indigo-700 border border-indigo-200">
                  SGM-MEMIR
                </span>
              )}
            </div>

            {/* Traffic Planner Mode T0-T6 (concise single-line with tooltip) */}
            <label className="flex flex-col gap-0.5">
              <span className="text-[10.5px] font-medium text-slate-600">{t.trafficPlanner}</span>
              <select
                id="traffic-planner-mode"
                name="traffic_planner_mode"
                aria-label={t.trafficPlanner}
                title={selectedTrafficInfo.tooltip}
                value={activeTrafficMode}
                onChange={(e) => onChangeValues({ traffic_planner_mode: e.target.value })}
                className="scada-input px-2 py-1 text-[11px] font-mono-num"
              >
                {trafficModes.map((m) => {
                  const info = trafficPlannerOptionInfo(m, lang);
                  return (
                    <option key={m} value={m} title={info.tooltip}>
                      {info.label}
                    </option>
                  );
                })}
              </select>
            </label>

            {/* Compact Track A Authority + Co-Design L0-L3 (layout-variant kept outside disabled Track A fieldset) */}
            <div className="flex flex-col gap-1.5">
              <label className="flex flex-col gap-0.5 text-[10px] font-semibold text-slate-700 min-w-0">
                <span className="truncate">{t.whatIfLayout}</span>
                <select
                  id="layout-variant"
                  aria-label={t.whatIfLayout}
                  aria-describedby="what-if-hint"
                  value={values.layout_variant ?? 'L0_frozen'}
                  disabled={!allowedWhatIf}
                  onChange={(event) => {
                    const variant = event.target.value as LayoutVariant;
                    onChangeValues({
                      ...resetFixed,
                      layout_variant: variant,
                      ...(variant !== 'L0_frozen' ? { enable_core_sched_joint: false } : {}),
                    });
                    onLayoutChange(values.layout, values.simulator, variant);
                  }}
                  className="scada-input px-1.5 py-1 text-[10.5px] min-w-0"
                >
                  {(config?.codesign_levels ?? CODESIGN_LEVELS).map((level) => (
                    <option key={level} value={level}>
                      {level === 'L0_frozen'
                        ? `L0 · ${t.defaultLayout}`
                        : `${level.slice(0, 2)} · ${t.layoutNames[level]}`}
                    </option>
                  ))}
                </select>
              </label>

              <fieldset
                id="fixed-layout-controls"
                disabled={fixedDisabled}
                title={fixedDisabled ? t.maps.safetyHint : undefined}
                className="grid gap-1.5 rounded-lg border border-sky-200/80 bg-sky-50/45 p-2 disabled:opacity-60"
              >
                <label className="flex flex-col gap-0.5 text-[10px] font-semibold text-slate-700 min-w-0">
                  <span className="truncate">{t.maps.authority}</span>
                  <select
                    id="fixed-authority"
                    className="scada-input px-1.5 py-1 text-[10.5px] min-w-0"
                    value={authority}
                    onChange={(event) => {
                      const next = event.target.value as FixedAuthority;
                      onChangeValues({
                        authority_level: next,
                        enable_a1_traffic_org:
                          next === 'A1_FIXED_TRAFFIC_ORG' && Boolean(values.enable_a1_traffic_org),
                        enable_fixed_layout_convoy:
                          next === 'A0_FIXED_STRICT' && Boolean(values.enable_fixed_layout_convoy),
                        ...(next === 'A1_FIXED_TRAFFIC_ORG'
                          ? { enable_core_sched_joint: false }
                          : {}),
                      });
                    }}
                  >
                    <option value="A0_FIXED_STRICT">{t.maps.authorityNames.A0_FIXED_STRICT}</option>
                    <option value="A1_FIXED_TRAFFIC_ORG">{t.maps.authorityNames.A1_FIXED_TRAFFIC_ORG}</option>
                  </select>
                </label>

                {/* B1 / B2 / B5 compact switches */}
                <div className="flex flex-col gap-1 pt-0.5">
                  {(
                    [
                      ['enable_smart_chaining', t.maps.b1],
                      ['enable_fixed_layout_convoy', t.maps.b2],
                      ['enable_a1_traffic_org', t.maps.b5],
                    ] as const
                  ).map(([key, label]) => (
                    <label
                      key={key}
                      className="flex items-center gap-1.5 text-[10.5px] text-slate-700 cursor-pointer"
                    >
                      <input
                        type="checkbox"
                        checked={Boolean(values[key])}
                        className="accent-sky-700 rounded"
                        onChange={(event) => {
                          const checked = event.target.checked;
                          onChangeValues({
                            [key]: checked,
                            ...(key === 'enable_a1_traffic_org' && checked
                              ? ({
                                  authority_level: 'A1_FIXED_TRAFFIC_ORG',
                                  enable_fixed_layout_convoy: false,
                                  enable_core_sched_joint: false,
                                } as const)
                              : key === 'enable_fixed_layout_convoy' && checked
                                ? ({
                                    authority_level: 'A0_FIXED_STRICT',
                                    enable_a1_traffic_org: false,
                                  } as const)
                                : {}),
                          });
                        }}
                      />
                      <span className="truncate">{label}</span>
                    </label>
                  ))}
                </div>
                {fixedDisabled && (
                  <span className="text-[9.5px] text-slate-500 leading-tight">{t.maps.safetyHint}</span>
                )}
              </fieldset>
            </div>
            <p id="what-if-hint" className="sr-only">
              {allowedWhatIf ? t.whatIfHint : t.whatIfRailwayHint}
            </p>

            {/* Opt-In Online / Dynamic / CoRe-Sched Joint Controls */}
            <fieldset className="grid gap-1 pt-1 border-t border-slate-100">
              <legend className="text-[10px] font-semibold text-slate-500 pb-0.5">
                {t.optInResearchControls}
              </legend>
              {(
                [
                  ['enable_online_crc_lns', t.onlineCrcLns],
                  ['enable_dynamic_recovery', t.dynamicRecovery],
                ] as const
              ).map(([field, label]) => (
                <label
                  key={field}
                  className="flex items-center gap-1.5 text-[10.5px] text-slate-700 cursor-pointer"
                >
                  <input
                    type="checkbox"
                    className="accent-sky-700 rounded"
                    checked={Boolean(values[field])}
                    onChange={(event) => onChangeValues({ [field]: event.target.checked })}
                  />
                  <span>{label}</span>
                </label>
              ))}
              <label
                className={`flex items-center gap-1.5 text-[10.5px] ${
                  coreSchedDisabled ? 'text-slate-400 cursor-not-allowed' : 'text-slate-700 cursor-pointer'
                }`}
                title={coreSchedDisabled ? t.coreSchedGuardHint : ie.governorHelp}
              >
                <input
                  id="enable-core-sched-joint"
                  type="checkbox"
                  disabled={coreSchedDisabled}
                  className="accent-sky-700 rounded"
                  checked={Boolean(values.enable_core_sched_joint)}
                  onChange={(event) => {
                    const checked = event.target.checked;
                    onChangeValues({
                      enable_core_sched_joint: checked,
                      ...(checked
                        ? {
                            authority_level: 'A0_FIXED_STRICT' as const,
                            enable_a1_traffic_org: false,
                          }
                        : {}),
                    });
                  }}
                />
                <span>{ie.governor}</span>
              </label>

              {values.enable_core_sched_joint && !coreSchedDisabled && (
                <label className="flex items-center justify-between gap-2 pl-5 pt-0.5 text-[10px] text-slate-600">
                  <span className="shrink-0">{t.coreSchedVariantLabel}</span>
                  <select
                    id="core-sched-variant"
                    value={values.core_sched_variant ?? 'S1_M1_Governor'}
                    onChange={(e) =>
                      onChangeValues({
                        core_sched_variant: e.target.value as
                          | 'S1_M1_Governor'
                          | 'S3_M1_M2_M3_Kitting',
                      })
                    }
                    className="scada-input px-1.5 py-0.5 text-[10px] font-mono-num min-w-0"
                  >
                    <option value="S1_M1_Governor">S1_M1_Governor</option>
                    <option value="S3_M1_M2_M3_Kitting">S3_M1_M2_M3_Kitting</option>
                  </select>
                </label>
              )}
            </fieldset>
          </div>
        )}

        {/* CARD 3: Collapsible Advanced Physics, WMS, Workload & Kernel Controls */}
        {!legacy && (
          <details
            id="advanced-run-options"
            className="group rounded-xl border border-slate-200/90 bg-white px-2.5 py-2 shadow-[0_1px_2px_rgba(15,23,42,0.03)]"
          >
            <summary className="list-none flex items-center justify-between gap-2 cursor-pointer select-none">
              <span className="inline-flex items-center gap-1 text-[10.5px] font-bold tracking-wide text-slate-700 uppercase">
                <ChevronRight className="w-3.5 h-3.5 text-slate-400 transition-transform group-open:rotate-90" />
                {t.secAdvancedPhysics}
              </span>
              <span className="inline-flex items-center gap-1">
                {isPresetManaged && (
                  <span className="px-1.5 py-0 rounded text-[9px] font-mono-num font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
                    {values.model_preset}
                  </span>
                )}
                {activeAdvancedCount > 0 && (
                  <span className="px-1.5 py-0 rounded text-[9px] font-mono-num font-semibold bg-sky-50 text-sky-700 border border-sky-200">
                    {activeAdvancedCount} {t.activeCountBadge}
                  </span>
                )}
              </span>
            </summary>

            <div className="mt-2 pt-2 border-t border-slate-100 flex flex-col gap-2.5 text-[10.5px] text-slate-700">
              {/* Subgroup A: High-Takt Shopfloor & WMS Physics */}
              <div className="flex flex-col gap-1.5">
                <div className="flex items-center justify-between">
                  <span className="text-[10px] font-semibold text-slate-500">
                    {t.highTaktOptionsTitle}
                  </span>
                  {isPresetManaged && (
                    <span className="text-[9px] text-slate-400">{t.presetManagedTag}</span>
                  )}
                </div>

                <div className="grid grid-cols-1 gap-1">
                  {(
                    [
                      ['g4_parallel_bays', t.g4ParallelBaysOpt],
                      ['non_nested_fleet', t.nonNestedFleetOpt],
                      ['dispatch_chaining', t.dispatchChainingOpt],
                      ['escrow_gated', t.escrowGatedOpt],
                      ['physical_feedback', t.physicalFeedbackOpt],
                      ['realistic_g4', t.realisticG4Opt],
                      ['asrs_physical_dispatch', t.asrsDispatchOpt],
                      ['enable_pdg_liveness', t.pdgLivenessOpt],
                    ] as const
                  ).map(([field, label]) => (
                    <label
                      key={field}
                      className="inline-flex items-center gap-1.5 cursor-pointer"
                    >
                      <input
                        type="checkbox"
                        checked={Boolean(values[field])}
                        onChange={(e) => patchPhysics({ [field]: e.target.checked })}
                        className="rounded border-slate-300 accent-sky-700"
                      />
                      <span>{label}</span>
                    </label>
                  ))}
                </div>

                <div className="grid grid-cols-2 gap-1.5 pt-1">
                  <label className="flex flex-col gap-0.5">
                    <span className="text-[10px] text-slate-500">{t.processTopologyLabel}</span>
                    <select
                      id="process-topology-mode"
                      className="scada-input px-1.5 py-1 text-[10.5px]"
                      value={values.process_topology_mode ?? 'flat_4branch'}
                      onChange={(e) =>
                        patchPhysics({
                          process_topology_mode: e.target.value as
                            | 'flat_4branch'
                            | 'nested_blocks',
                        })
                      }
                    >
                      <option value="flat_4branch">{t.topoFlat}</option>
                      <option value="nested_blocks">{t.topoNested}</option>
                    </select>
                  </label>
                  <label className="flex flex-col gap-0.5">
                    <span className="text-[10px] text-slate-500">{t.wmsModeLabel}</span>
                    <select
                      id="wms-inventory-mode"
                      className="scada-input px-1.5 py-1 text-[10.5px]"
                      value={values.wms_inventory_mode ?? 'legacy_accounting'}
                      onChange={(e) =>
                        patchPhysics({
                          wms_inventory_mode: e.target.value as
                            | 'legacy_accounting'
                            | 'strict_causal',
                        })
                      }
                    >
                      <option value="legacy_accounting">{t.wmsLegacy}</option>
                      <option value="strict_causal">{t.wmsStrict}</option>
                    </select>
                  </label>
                  <label className="flex flex-col gap-0.5">
                    <span className="text-[10px] text-slate-500">{t.disturbanceLabel}</span>
                    <select
                      id="f2-disturbance-profile"
                      className="scada-input px-1.5 py-1 text-[10.5px]"
                      value={values.f2_disturbance_profile ?? 'nominal'}
                      onChange={(e) =>
                        onChangeValues({
                          f2_disturbance_profile: e.target.value as 'nominal' | 'perturbed',
                        })
                      }
                    >
                      <option value="nominal">{t.disturbanceNominal}</option>
                      <option value="perturbed">{t.disturbancePerturbed}</option>
                    </select>
                  </label>
                  <label className="flex flex-col gap-0.5">
                    <span className="text-[10px] text-slate-500">{t.wipCapLabel}</span>
                    <input
                      id="wip-cap"
                      type="number"
                      min={limits?.wip_cap?.minimum ?? 1}
                      max={limits?.wip_cap?.maximum ?? 50}
                      step={1}
                      value={values.wip_cap ?? 6}
                      onChange={(e) =>
                        onChangeValues({ wip_cap: Math.max(1, e.target.valueAsNumber || 6) })
                      }
                      className="scada-input px-1.5 py-1 text-[10.5px] font-mono-num"
                    />
                  </label>
                </div>
              </div>

              {/* Subgroup B: Release Profile, Priority & Execution Kernel */}
              <div className="pt-2 border-t border-slate-100 flex flex-col gap-1.5">
                <span className="text-[10px] font-semibold text-slate-500">
                  {t.researchControls}
                </span>
                <div className="grid grid-cols-2 gap-1.5">
                  <label className="flex flex-col gap-0.5">
                    <span className="text-[10px] text-slate-500">{t.releaseProfile}</span>
                    <select
                      className="scada-input px-1.5 py-1 text-[10.5px]"
                      value={values.release_policy ?? 'static'}
                      onChange={(e) => onChangeValues({ release_policy: e.target.value })}
                    >
                      <option value="static">{t.releaseSingleWave}</option>
                      {(config?.research_release_policies ?? []).map((p) => (
                        <option key={p} value={p}>
                          {p}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="flex flex-col gap-0.5">
                    <span className="text-[10px] text-slate-500">{t.shiftDays}</span>
                    <input
                      className="scada-input px-1.5 py-1 text-[10.5px] font-mono-num"
                      type="number"
                      min={1}
                      max={4}
                      step={1}
                      value={values.shift_days ?? 1}
                      onChange={(e) =>
                        onChangeValues({ shift_days: e.target.valueAsNumber || 1 })
                      }
                    />
                  </label>
                  <label className="flex flex-col gap-0.5">
                    <span className="text-[10px] text-slate-500">{t.repairMix}</span>
                    <select
                      className="scada-input px-1.5 py-1 text-[10.5px]"
                      value={values.repair_class_mix ?? ''}
                      onChange={(e) =>
                        onChangeValues({ repair_class_mix: e.target.value || null })
                      }
                    >
                      <option value="">{t.researchDefault}</option>
                      {['standard', 'balanced', 'heavy_peak'].map((p) => (
                        <option key={p} value={p}>
                          {p}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="flex flex-col gap-0.5">
                    <span className="text-[10px] text-slate-500">{t.stationPriority}</span>
                    <select
                      className="scada-input px-1.5 py-1 text-[10.5px]"
                      value={values.station_priority_mode ?? 'fifo'}
                      onChange={(e) =>
                        onChangeValues({ station_priority_mode: e.target.value })
                      }
                    >
                      {[
                        'fifo',
                        'edd',
                        'spt',
                        'cr',
                        'bottleneck_slack',
                        'coupled_lookahead',
                      ].map((p) => (
                        <option key={p} value={p}>
                          {p}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="flex flex-col gap-0.5">
                    <span className="text-[10px] text-slate-500">{t.conflictLockLabel}</span>
                    <select
                      id="conflict-lock-mode"
                      className="scada-input px-1.5 py-1 text-[10.5px]"
                      value={values.conflict_lock_mode ?? 'boundary'}
                      onChange={(e) =>
                        patchPhysics({
                          conflict_lock_mode: e.target.value as 'boundary' | 'legacy_union',
                        })
                      }
                    >
                      <option value="boundary">{t.lockBoundary}</option>
                      <option value="legacy_union">{t.lockLegacyUnion}</option>
                    </select>
                  </label>
                  <label className="flex flex-col gap-0.5">
                    <span className="text-[10px] text-slate-500">{t.reservationBackendLabel}</span>
                    <select
                      id="reservation-backend-select"
                      className="scada-input px-1.5 py-1 text-[10.5px]"
                      value={values.reservation_backend ?? 'auto'}
                      onChange={(e) =>
                        onChangeValues({
                          reservation_backend: e.target.value as
                            | 'auto'
                            | 'native'
                            | 'python_fallback',
                        })
                      }
                    >
                      <option value="auto">{t.backendAuto}</option>
                      <option value="native">{t.backendNative}</option>
                      <option value="python_fallback">{t.backendPython}</option>
                    </select>
                  </label>
                </div>

                <div className="grid grid-cols-1 gap-1 pt-0.5">
                  {(
                    [
                      ['enable_hj_coopt', 'HJ-CoOpt'],
                      ['enable_traffic_production_feedback', t.trafficFeedback],
                      ['work_budget_matched', t.matchedWork],
                      ['enable_commitment_preemption', t.commitmentPreemption],
                    ] as const
                  ).map(([key, label]) => (
                    <label
                      key={key}
                      className="flex items-center gap-1.5 cursor-pointer"
                    >
                      <input
                        type="checkbox"
                        className="accent-sky-700 rounded"
                        checked={values[key] ?? false}
                        onChange={(e) => onChangeValues({ [key]: e.target.checked })}
                      />
                      <span>{label}</span>
                    </label>
                  ))}
                </div>
              </div>
            </div>
          </details>
        )}
      </form>

      {/* Active Session Telemetry Audit Card (cleanly separated from pre-run config) */}
      {frame?.layout_variant && mode !== 'PHYSICAL_F3_DEFERRED' && (
        <section
          id="research-run-audit"
          className="rounded-xl border border-sky-200 bg-sky-50/60 p-2.5 text-[10.5px] text-slate-700 flex flex-col gap-1.5"
        >
          <h3 className="font-bold text-slate-800 text-[11px]">
            {mode === 'OFFLINE_REPLAY' ? t.recordedRunSettings : t.activeRunSettings}
          </h3>
          <dl className="grid grid-cols-[1fr_auto] gap-x-2 gap-y-0.5 [&>dd]:text-right [&>dd]:font-mono-num">
            <dt>{t.layoutLabel}</dt>
            <dd>{t.layoutNames[frame.layout_variant]}</dd>
            <dt>{t.onlineCrcLns}</dt>
            <dd>{frame.enable_online_crc_lns ? t.enabled : t.disabled}</dd>
            <dt>{t.dynamicRecovery}</dt>
            <dd>{frame.enable_dynamic_recovery ? t.enabled : t.disabled}</dd>
            {frame.core_sched_joint?.enabled && (
              <>
                <dt>{ie.deferrals}</dt>
                <dd data-core-deferrals>{frame.core_sched_joint.home_dispatch_deferrals}</dd>
                <dt>{ie.wait}</dt>
                <dd data-core-wait>{(100 * frame.core_sched_joint.wait_share).toFixed(1)}%</dd>
              </>
            )}
            {onlineAudit?.enabled && (
              <>
                <dt>{t.replans}</dt>
                <dd>{onlineAudit.replans}</dd>
                <dt>{t.maxReplanMs}</dt>
                <dd>{onlineAudit.max_replan_ms?.toFixed(2)}</dd>
              </>
            )}
            {recoveryAudit?.enabled && (
              <>
                <dt>{t.selectiveDeferrals}</dt>
                <dd>{recoveryAudit.selective_deferrals}</dd>
                <dt>{t.healthyBypasses}</dt>
                <dd>{recoveryAudit.healthy_bypasses}</dd>
                <dt>{t.reworkActivations}</dt>
                <dd>{recoveryAudit.rework_surge_activations}</dd>
              </>
            )}
          </dl>

          {traffic && (
            <dl className="grid grid-cols-[1fr_auto] gap-x-2 gap-y-0.5 pt-1 border-t border-sky-200/70 [&>dd]:text-right [&>dd]:font-mono-num">
              <dt>{t.trafficPeaks}</dt>
              <dd>
                {traffic.peak_traveling_agvs} / {traffic.peak_busy_agvs}
              </dd>
              <dt>{t.trafficWait}</dt>
              <dd>
                {seconds(traffic.waiting_reservation_s)} / {percent(traffic.reservation_wait_share)}
              </dd>
              {busiestLocks.map(([resource, waiting]) => (
                <div key={resource} className="contents">
                  <dt className="break-all text-[10px] text-slate-600">{resource}</dt>
                  <dd className="text-[10px]">{seconds(waiting)}</dd>
                </div>
              ))}
            </dl>
          )}

          {research?.effective_transport_ratio !== undefined && (
            <dl className="grid grid-cols-[1fr_auto] gap-x-2 gap-y-0.5 pt-1 border-t border-sky-200/70 [&>dd]:text-right [&>dd]:font-mono-num">
              <dt>{t.kpiDisassembly}</dt>
              <dd>
                {percent(research.within_3h_from_disassembly_ratio)} /{' '}
                {seconds(research.mean_turnaround_from_disassembly_s)}
              </dd>
              <dt>{t.kpiArrival}</dt>
              <dd>
                {percent(research.within_3h_from_arrival_ratio)} /{' '}
                {seconds(research.restricted_turnaround_from_arrival_s)}
              </dd>
              <dt>{t.kpiConcurrency}</dt>
              <dd>
                {research.active_concurrent_agvs} / {research.peak_concurrent_agvs}
              </dd>
              <dt>{t.kpiTransport}</dt>
              <dd>{percent(research.effective_transport_ratio)}</dd>
              <dt>{t.kpiPreemption}</dt>
              <dd>
                {research.commitment_audit?.preempt_accepted ?? 0} /{' '}
                {research.commitment_audit?.preempt_attempts ?? 0}
              </dd>
            </dl>
          )}
        </section>
      )}

      {/* CARD 4: Live Operations, Data Source Switching, Orders & Faults */}
      <div className="rounded-xl border border-slate-200/90 bg-white p-2.5 flex flex-col gap-2 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
        <span className="text-[10.5px] font-bold tracking-wide text-slate-700 uppercase">
          {t.secLiveOperations}
        </span>

        {/* Source Mode Switching */}
        <div className="flex flex-wrap gap-1.5">
          <button
            id="replay"
            type="button"
            disabled={busy || !hasSimulation || mode === 'OFFLINE_REPLAY'}
            onClick={onReplay}
            className="flex-1 inline-flex items-center justify-center gap-1 py-1.5 px-2 rounded-md text-[10.5px] font-semibold bg-indigo-50 border border-indigo-200 text-indigo-700 hover:bg-indigo-100 disabled:opacity-40 cursor-pointer transition"
          >
            <History className="w-3 h-3" />
            {t.replayRecording}
          </button>

          <button
            id="physical"
            type="button"
            disabled={
              busy ||
              !config ||
              mode === 'PHYSICAL_F3_DEFERRED' ||
              (map?.scenario_id ?? values.layout).startsWith('custom:')
            }
            onClick={onPhysical}
            className="flex-1 inline-flex items-center justify-center gap-1 py-1.5 px-2 rounded-md text-[10.5px] font-semibold bg-amber-50 border border-amber-200 text-amber-800 hover:bg-amber-100 disabled:opacity-40 cursor-pointer transition"
          >
            <Radio className="w-3 h-3" />
            {t.f3Telemetry}
          </button>

          <button
            id="simulation"
            type="button"
            hidden={!hasSimulation || mode === 'SIMULATION_LIVE'}
            disabled={busy}
            onClick={onReturnToSim}
            className="w-full inline-flex items-center justify-center gap-1.5 py-1.5 px-2 rounded-md text-[10.5px] font-semibold bg-emerald-50 border border-emerald-300 text-emerald-800 hover:bg-emerald-100 disabled:opacity-40 cursor-pointer transition"
          >
            <RotateCcw className="w-3 h-3" />
            {t.returnToSim}
          </button>
        </div>

        {/* Exports */}
        <a
          id="export-tasks"
          hidden={!showLegacyExport}
          href={sessionId ? `/api/runs/${encodeURIComponent(sessionId)}/export?kind=tasks` : '#'}
          download={sessionId ? `${sessionId}_tasks.csv` : undefined}
          className="inline-flex items-center justify-center gap-1.5 py-1.5 px-2.5 rounded-md text-[11px] font-semibold bg-emerald-50 border border-emerald-300 text-emerald-800 hover:bg-emerald-100 transition"
        >
          <Download className="w-3.5 h-3.5" />
          {t.downloadCsv}
        </a>

        <a
          id="export-audit"
          hidden={!showAuditExport}
          href={sessionId ? `/api/runs/${encodeURIComponent(sessionId)}/audit_bundle` : '#'}
          download={sessionId ? `${sessionId}_audit_bundle.json` : undefined}
          className="inline-flex items-center justify-center gap-1.5 py-1.5 px-2.5 rounded-md text-[11px] font-semibold bg-sky-50 border border-sky-300 text-sky-800 hover:bg-sky-100 transition"
        >
          <FileJson className="w-3.5 h-3.5" />
          {t.exportAuditBundle}
        </a>

        {/* F3 Deferred Telemetry Bridge Form */}
        <form
          id="bridge-form"
          hidden={mode !== 'PHYSICAL_F3_DEFERRED'}
          onSubmit={(e) => {
            e.preventDefault();
            onAttachBridge(bridgeHost, bridgePort);
          }}
          className="rounded-lg border border-amber-300 bg-amber-50/70 p-2 flex flex-col gap-1.5"
        >
          <div className="text-[10.5px] font-bold text-amber-800 flex items-center gap-1.5">
            <Radio className="w-3.5 h-3.5" />
            {t.bridgeTitle}
          </div>
          <div className="grid grid-cols-2 gap-1.5">
            <label className="flex flex-col gap-0.5">
              <span className="text-[10px] text-slate-600">{t.bridgeHost}</span>
              <input
                name="host"
                required
                value={bridgeHost}
                onChange={(e) => setBridgeHost(e.target.value)}
                className="scada-input px-1.5 py-1 text-[11px] font-mono-num"
              />
            </label>
            <label className="flex flex-col gap-0.5">
              <span className="text-[10px] text-slate-600">{t.bridgePort}</span>
              <input
                name="port"
                type="number"
                min={1}
                max={65535}
                required
                value={bridgePort}
                onChange={(e) => setBridgePort(e.target.valueAsNumber)}
                className="scada-input px-1.5 py-1 text-[11px] font-mono-num"
              />
            </label>
          </div>
          <div className="flex gap-1.5">
            <button
              id="attach-bridge"
              type="submit"
              disabled={busy}
              className="flex-1 py-1 px-2 rounded text-[10.5px] font-semibold bg-amber-600 text-white hover:bg-amber-500 disabled:opacity-40 cursor-pointer"
            >
              {t.attachBridge}
            </button>
            <button
              id="detach-bridge"
              type="button"
              disabled={busy}
              onClick={onDetachBridge}
              className="py-1 px-2.5 rounded text-[10.5px] font-medium bg-white border border-slate-300 text-slate-700 hover:bg-slate-50 disabled:opacity-40 cursor-pointer"
            >
              {t.detachBridge}
            </button>
          </div>
        </form>

        {/* Station Order & Urgent Task Dispatcher (Unified with component/preemption options!) */}
        <details
          id="legacy-actions"
          hidden={!showTransportOrders}
          className="rounded-lg border border-slate-200 bg-slate-50 p-2"
        >
          <summary className="text-[11px] font-semibold text-sky-800 cursor-pointer select-none">
            {t.transportOrders}
          </summary>
          <div className="mt-2 flex flex-col gap-2">
            <p id="order-node" className="text-[10.5px] font-mono-num text-slate-700">
              {selectedNode ? `${t.selectedNodePrefix} ${selectedNode.id}` : t.selectNodeHint}
            </p>
            <button
              id="order"
              type="button"
              disabled={busy || !active || !selectedNode || frame?.session_scope === 'fleet_probe'}
              onClick={onOrderAtNode}
              className="inline-flex items-center justify-center gap-1.5 py-1.5 px-2.5 rounded-md text-[11px] font-semibold bg-sky-50 border border-sky-300 text-sky-800 hover:bg-sky-100 disabled:opacity-40 cursor-pointer"
            >
              <Send className="w-3 h-3" />
              {t.orderAtSelected}
            </button>

            <form
              id="urgent-form"
              onSubmit={(e) => {
                e.preventDefault();
                onInsertUrgent(pickup, dropoff, simulationIsLegacy ? undefined : urgent);
              }}
              className="grid grid-cols-2 gap-1.5 pt-2 border-t border-slate-200"
            >
              <label className="flex flex-col gap-0.5">
                <span className="text-[10px] text-slate-600">{t.pickup}</span>
                <select
                  id="pickup"
                  required
                  value={pickup}
                  onChange={(e) => setPickup(e.target.value)}
                  className="scada-input px-1.5 py-1 text-[10.5px] font-mono-num"
                >
                  {nodes.map((n) => (
                    <option key={n.id} value={n.id}>
                      {n.id}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex flex-col gap-0.5">
                <span className="text-[10px] text-slate-600">{t.dropoff}</span>
                <select
                  id="dropoff"
                  required
                  value={dropoff}
                  onChange={(e) => setDropoff(e.target.value)}
                  className="scada-input px-1.5 py-1 text-[10.5px] font-mono-num"
                >
                  {nodes.map((n) => (
                    <option key={n.id} value={n.id}>
                      {n.id}
                    </option>
                  ))}
                </select>
              </label>

              {!simulationIsLegacy && (
                <>
                  <label className="flex flex-col gap-0.5">
                    <span className="text-[10px] text-slate-600">{t.urgentComponent}</span>
                    <select
                      className="scada-input px-1.5 py-1 text-[10.5px]"
                      value={urgent.component ?? 'brake_valve'}
                      onChange={(e) => setUrgent({ ...urgent, component: e.target.value })}
                    >
                      {['brake_valve', 'bogie', 'wheelset', 'coupler'].map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="flex flex-col gap-0.5">
                    <span className="text-[10px] text-slate-600">{t.urgentPreempt}</span>
                    <select
                      className="scada-input px-1.5 py-1 text-[10.5px]"
                      value={String(urgent.allow_preempt_unpicked ?? '')}
                      onChange={(e) =>
                        setUrgent({
                          ...urgent,
                          allow_preempt_unpicked: e.target.value
                            ? e.target.value === 'true'
                            : undefined,
                        })
                      }
                    >
                      <option value="">{t.researchDefault}</option>
                      <option value="true">{t.researchAllow}</option>
                      <option value="false">{t.researchDisallow}</option>
                    </select>
                  </label>
                  <label className="flex flex-col gap-0.5">
                    <span className="text-[10px] text-slate-600">{t.urgentJob}</span>
                    <input
                      className="scada-input px-1.5 py-1 text-[10.5px] font-mono-num"
                      type="number"
                      min={0}
                      step={1}
                      value={urgent.existing_job_id ?? ''}
                      onChange={(e) =>
                        setUrgent({
                          ...urgent,
                          existing_job_id: e.target.value ? e.target.valueAsNumber : undefined,
                        })
                      }
                    />
                  </label>
                  <label className="flex flex-col gap-0.5">
                    <span className="text-[10px] text-slate-600">{t.urgentWagon}</span>
                    <input
                      className="scada-input px-1.5 py-1 text-[10.5px] font-mono-num"
                      type="number"
                      min={0}
                      step={1}
                      value={urgent.wagon_id ?? ''}
                      onChange={(e) =>
                        setUrgent({
                          ...urgent,
                          wagon_id: e.target.value ? e.target.valueAsNumber : undefined,
                        })
                      }
                    />
                  </label>
                </>
              )}

              <button
                id="urgent"
                type="submit"
                disabled={busy || !active}
                className="col-span-2 inline-flex items-center justify-center gap-1.5 py-1.5 px-2.5 rounded-md text-[11px] font-semibold bg-amber-50 border border-amber-300 text-amber-800 hover:bg-amber-100 disabled:opacity-40 cursor-pointer"
              >
                <Zap className="w-3 h-3" />
                {t.insertUrgent}
              </button>
            </form>
          </div>
        </details>

        {/* Controlled Fault & Serial Mismatch Injection (Unified Live) */}
        <details
          id="fault-panel"
          hidden={!showFaultPanel}
          className="rounded-lg border border-rose-200 bg-rose-50/40 p-2"
        >
          <summary className="text-[11px] font-semibold text-rose-800 cursor-pointer select-none flex items-center gap-1.5">
            <Bug className="w-3.5 h-3.5" />
            <span>{t.faultInjectionTitle}</span>
          </summary>
          <div className="mt-2 flex flex-col gap-1.5">
            <label className="flex items-center justify-between gap-2 text-[10.5px] text-slate-700">
              <span>{t.faultDurationLabel}</span>
              <input
                id="fault-duration"
                type="number"
                min={1}
                max={7200}
                value={faultDuration}
                onChange={(e) =>
                  setFaultDuration(Math.max(1, e.target.valueAsNumber || 300))
                }
                className="scada-input w-20 px-2 py-0.5 text-[10.5px] font-mono-num"
              />
            </label>
            <div className="grid grid-cols-2 gap-1.5">
              <button
                id="fault-lane"
                type="button"
                disabled={busy || !active}
                onClick={() =>
                  onInjectFault?.('lane_closure', selectedNode?.id ?? null, faultDuration)
                }
                className="py-1.5 px-2 rounded-md text-[10.5px] font-semibold bg-white border border-rose-300 text-rose-800 hover:bg-rose-50 disabled:opacity-40 cursor-pointer"
              >
                {t.faultLaneBtn}
              </button>
              <button
                id="fault-bay"
                type="button"
                disabled={busy || !active}
                onClick={() =>
                  onInjectFault?.('bay_outage', selectedNode?.id ?? null, faultDuration)
                }
                className="py-1.5 px-2 rounded-md text-[10.5px] font-semibold bg-white border border-rose-300 text-rose-800 hover:bg-rose-50 disabled:opacity-40 cursor-pointer"
              >
                {t.faultBayBtn}
              </button>
              <button
                id="fault-serial"
                type="button"
                disabled={busy || !active}
                onClick={() => onInjectFault?.('wrong_serial', null, faultDuration)}
                className="col-span-2 py-1.5 px-2 rounded-md text-[10.5px] font-semibold bg-rose-600 text-white hover:bg-rose-500 disabled:opacity-40 cursor-pointer"
              >
                {t.faultSerialBtn}
              </button>
            </div>
          </div>
        </details>
      </div>
    </section>
  );
}
