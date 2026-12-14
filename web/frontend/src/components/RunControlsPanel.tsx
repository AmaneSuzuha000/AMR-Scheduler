import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Bug,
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
import {
  clearApiToken,
  downloadAuthenticatedFile,
  getApiToken,
  setApiToken,
} from '../lib/api';
import { CORE_MV5_MAPS, EXECUTION_STRATEGIES } from '../lib/types';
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
  SimulatorMode,
  UrgentOptions,
} from '../lib/types';

export interface RunFormValues extends ResearchRunOptions, Partial<FixedLayoutFlags> {
  authority_level?: FixedAuthority;
  layout: string;
  simulator: SimulatorMode;
  model_preset?: 'custom' | 'M2-Std' | 'M2-Ext' | 'M2-Lite' | 'M2-Ext-V4';
  n_agvs: number;
  n_tasks: number;
  shift_hours: number;
  kitting_mode: string;
  speed: number;
  max_steps: number;
  max_steps_overridden?: boolean;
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
  onStep: () => void;
  onReset: () => void;
  onPause: () => void;
  onResume: () => void;
  onStop: () => void;
  onApplySpeed: () => void;
}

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
  if (
    (values.model_preset === 'M2-Ext' || values.model_preset === 'M2-Ext-V4') &&
    values.layout_variant === 'L0_frozen'
  ) {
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
  onStep,
  onReset,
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

        <button id="step" type="button" onClick={onStep} disabled={busy || lifecycle !== 'paused'} className="rounded border border-slate-300 bg-white px-1 py-1 text-[10.5px] disabled:opacity-40">{t.stepAction}</button>
        <button id="reset" type="button" onClick={onReset} disabled={busy || !config} className="rounded border border-slate-300 bg-white px-1 py-1 text-[10.5px] disabled:opacity-40">{t.resetAction}</button>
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
  const [apiTokenValue, setApiTokenValue] = useState(() => getApiToken());
  const [tokenStatus, setTokenStatus] = useState<'idle' | 'saved'>('idle');
  const [exportBusy, setExportBusy] = useState<'tasks' | 'audit' | null>(null);
  const [exportError, setExportError] = useState('');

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
  const limits = config?.limits;
  const research = frame?.state?.rf_mars;
  const onlineAudit = frame?.online_crc_lns_audit;
  const recoveryAudit = frame?.dynamic_recovery_audit;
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

  const selectLayout = (layout: string) => {
    const entry = scenarios.find((item) => item.scenario_id === layout);
    const custom = layout.startsWith('custom:');
    onChangeValues({
      layout, simulator: 'unified', layout_variant: 'L0_frozen',
      execution_strategy: custom ? 'standard' : values.execution_strategy === 'a2_codesign' ? 'standard' : values.execution_strategy,
      n_agvs: Math.min(values.n_agvs, entry?.authored_parking_slots || values.n_agvs),
      model_preset: custom && !entry?.supported_modes.includes('M2-Std') ? 'custom' : 'M2-Std',
    });
    onLayoutChange(layout, 'unified', 'L0_frozen');
  };
  const selectStrategy = (execution_strategy: NonNullable<RunFormValues['execution_strategy']>) => {
    const layout_variant = execution_strategy === 'a2_codesign' ? 'L1_dock_decoupled' : 'L0_frozen';
    const layout = execution_strategy === 'a2_codesign' ? 'railway03_slp' : values.layout;
    onChangeValues({ execution_strategy, layout, layout_variant });
    onLayoutChange(layout, 'unified', layout_variant);
  };
  const handleSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    onStart();
  };

  const saveApiToken = () => {
    setApiToken(apiTokenValue);
    setApiTokenValue(getApiToken());
    setTokenStatus('saved');
  };

  const clearToken = () => {
    clearApiToken();
    setApiTokenValue('');
    setTokenStatus('saved');
  };

  const handleExport = (kind: 'tasks' | 'audit') => {
    if (!sessionId) return;
    const url =
      kind === 'tasks'
        ? `/api/runs/${encodeURIComponent(sessionId)}/export?kind=tasks`
        : `/api/runs/${encodeURIComponent(sessionId)}/audit_bundle`;
    const filename = kind === 'tasks' ? `${sessionId}_tasks.csv` : `${sessionId}_audit_bundle.json`;
    setExportBusy(kind);
    setExportError('');
    void downloadAuthenticatedFile(url, filename)
      .catch((err) => setExportError(err instanceof Error ? err.message : String(err)))
      .finally(() => setExportBusy(null));
  };

  const trafficModes = ['T0_contiguous', 'T3_ea_cpsipp', 'T6_sgm_memir'];
  const selectedTrafficInfo = trafficPlannerOptionInfo(values.traffic_planner_mode ?? 'T6_sgm_memir', lang);
  const coreMaps = CORE_MV5_MAPS.map((id) => scenarios.find((entry) => entry.scenario_id === id)).filter((entry): entry is ScenarioEntry => Boolean(entry));
  const customMaps = scenarios.filter((entry) => entry.scenario_id.startsWith('custom:'));
  const fieldClass = 'flex flex-col gap-0.5 min-w-0 text-[10.5px] text-slate-600';
  const inputClass = 'scada-input px-1.5 py-1 text-[11px] font-mono-num min-w-0';
  const cardClass = 'rounded-xl border border-slate-200/90 bg-white p-2.5 flex flex-col gap-2 shadow-sm';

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
        <div className={`${cardClass} border-t-2 border-t-sky-500`} data-run-tier="core">
          <div className="flex justify-between gap-1 text-[10.5px] font-bold text-slate-700">
            <span>{t.secCoreSetup}</span>
            <span className="text-emerald-700">{scenario?.maturity ?? 'MV5'} · {scenario?.authored_parking_slots ?? 24} {t.maps.slots}</span>
          </div>
          <label id="layout-field" className={fieldClass}>{t.layoutLabel}
            <select id="fLayout" aria-label={t.layoutLabel} value={values.layout} onChange={(e) => selectLayout(e.target.value)} className={inputClass}>
              <optgroup label={lang === 'zh' ? '核心 MV5 工业地图' : 'Core MV5 Industrial Maps'}>
                {(coreMaps.length ? coreMaps : CORE_MV5_MAPS.map((id) => ({ scenario_id: id, maturity: 'MV5' }))).map((entry) => <option key={entry.scenario_id} value={entry.scenario_id}>{scenarioDisplayName(entry.scenario_id, lang)} · {entry.maturity}</option>)}
              </optgroup>
              {customMaps.length > 0 && <optgroup label={lang === 'zh' ? '用户自定义地图' : 'User Custom Maps'}>
                {customMaps.map((entry) => <option key={entry.scenario_id} value={entry.scenario_id}>{entry.scenario_id} · {entry.maturity}</option>)}
              </optgroup>}
            </select>
          </label>
          <div className="grid grid-cols-2 gap-1.5">
            <label className={fieldClass}>{t.agvsLabel}<input id="n_agvs" aria-label={t.agvsLabel} type="number" min="1" max={scenario?.authored_parking_slots || limits?.n_agvs.maximum || 200} required value={values.n_agvs} onChange={(e) => onChangeValues({ n_agvs: e.target.valueAsNumber })} className={inputClass} /></label>
            <label className={fieldClass}>{t.wagonsTasksLabel}<input id="n_tasks" aria-label={t.wagonsTasksLabel} type="number" min="1" max="300" required value={values.n_tasks} onChange={(e) => onChangeValues({ n_tasks: e.target.valueAsNumber })} className={inputClass} /></label>
          </div>
          <div className="flex gap-1">{fleetPresets.map((n) => <button key={n} type="button" onClick={() => onChangeValues({ n_agvs: n })} className="flex-1 rounded border border-slate-200 bg-slate-50 text-[10px]">{n}</button>)}</div>
          <div className="grid grid-cols-2 gap-1.5">
            <label className={fieldClass}>{t.shiftPresetLabel}<select id="shift-hours" aria-label={t.shiftPresetLabel} value={values.shift_hours} onChange={(e) => { const hours = Number(e.target.value); onChangeValues({ shift_hours: hours, ...(!values.max_steps_overridden ? { max_steps: hours * 3600 } : {}) }); }} className={inputClass}>{[8, 16, 20, 24].map((h) => <option key={h} value={h}>{h}h</option>)}</select></label>
            <label className={fieldClass}>{t.modelPresetLabel}<select id="model-preset" aria-label={t.modelPresetLabel} value={values.model_preset} disabled={values.layout.startsWith('custom:') && !scenario?.supported_modes.includes('M2-Std')} onChange={(e) => onChangeValues({ model_preset: e.target.value as RunFormValues['model_preset'] })} className={inputClass}><option value="M2-Std">M2-Std</option><option value="M2-Ext">M2-Ext</option><option value="M2-Ext-V4">M2-Ext-V4</option></select></label>
            <label className={fieldClass}>{t.speedLabel}<input id="speed" aria-label={t.speedLabel} type="number" min="0" max="50000" required value={values.speed} onChange={(e) => onChangeValues({ speed: e.target.valueAsNumber })} className={inputClass} /></label>
            <label className={fieldClass}>{t.seedLabel}<input id="seed" aria-label={t.seedLabel} type="number" min="0" max="99999" required value={values.seed} onChange={(e) => onChangeValues({ seed: e.target.valueAsNumber })} className={inputClass} /></label>
          </div>
          <label className={fieldClass}>{t.kittingLabel}<select id="kitting-mode" aria-label={t.kittingLabel} value={values.kitting_mode} onChange={(e) => onChangeValues({ kitting_mode: e.target.value })} className={inputClass}>{(config?.kitting_modes ?? ['SERIAL_MATCHED', 'INTERCHANGEABLE_POOL', 'HYBRID_KITTING']).map((mode) => <option key={mode} value={mode}>{kittingDisplayName(mode, lang)}</option>)}</select></label>
          <div className="flex gap-1" aria-label={t.speedQuickLabel}>{SPEED_PRESETS.map((preset) => <button key={preset.value} type="button" onClick={() => onQuickSpeed(preset.value)} className="flex-1 rounded border border-slate-200 bg-slate-50 text-[10px]">{preset.label}</button>)}</div>
          {!canLaunch && <p role="status" className="text-[10px] text-amber-800">{t.maps.noSession}</p>}
        </div>
        <div className={cardClass} data-run-tier="strategy">
          <h3 className="text-[10.5px] font-bold text-slate-700">{t.secTrafficAuthority}</h3>
          <label className={fieldClass}>{t.trafficPlanner}<select id="traffic-planner-mode" aria-label={t.trafficPlanner} value={values.traffic_planner_mode} onChange={(e) => onChangeValues({ traffic_planner_mode: e.target.value })} className={inputClass}>{trafficModes.map((mode) => <option key={mode} value={mode}>{trafficPlannerOptionInfo(mode, lang).label}</option>)}</select></label>
          <small className="text-[9px] text-slate-500">{selectedTrafficInfo.tooltip}</small>
          <label className={fieldClass}>{t.executionStrategyLabel}<select id="execution-strategy" aria-label={t.executionStrategyLabel} value={values.execution_strategy ?? 'standard'} onChange={(e) => selectStrategy(e.target.value as NonNullable<RunFormValues['execution_strategy']>)} className={inputClass}>{EXECUTION_STRATEGIES.map((strategy) => <option key={strategy} value={strategy} disabled={values.layout.startsWith('custom:') && strategy !== 'standard'}>{t.executionStrategies[strategy]}</option>)}</select></label>
          <div className="grid grid-cols-1 gap-1 text-[10px] text-slate-700">
            <label className="flex items-center gap-1.5"><input id="enable-online-crc-lns" type="checkbox" checked={values.enable_online_crc_lns ?? false} onChange={(e) => onChangeValues({ enable_online_crc_lns: e.target.checked })} />{t.onlineCrcLns}</label>
            <label className="flex items-center gap-1.5"><input id="enable-dynamic-recovery" type="checkbox" checked={values.enable_dynamic_recovery ?? false} onChange={(e) => onChangeValues({ enable_dynamic_recovery: e.target.checked })} />{t.dynamicRecovery}</label>
            <label className="flex items-center gap-1.5"><input id="enable-v400" type="checkbox" checked={values.enable_v400 ?? false} onChange={(e) => onChangeValues({ enable_v400: e.target.checked })} />{t.v400Toggle}<span className="text-[9px] font-mono-num text-slate-500">M2-Ext-V4</span></label>
          </div>
        </div>
        <details id="advanced-run-options" className={cardClass} data-run-tier="tuning">
          <summary className="cursor-pointer text-[10.5px] font-bold text-slate-700">{t.tuningDrawerLabel}</summary>
          <div className="grid gap-2 pt-2">
            <div className="grid grid-cols-2 gap-1.5">
              <label className={fieldClass}>{(lang === 'zh' ? '投放策略' : 'Release policy')}<select id="release-policy" value={values.release_policy} onChange={(e) => onChangeValues({ release_policy: e.target.value })} className={inputClass}>{['static', 'uniform_1x', 'conwip_gated'].map((policy) => <option key={policy} value={policy}>{policy}</option>)}</select></label>
              <label className={fieldClass}>{t.wipCapLabel}<input id="wip-cap" type="number" min="1" max="50" value={values.wip_cap} onChange={(e) => onChangeValues({ wip_cap: e.target.valueAsNumber })} className={inputClass} /></label>
            </div>
            <label className={fieldClass}>{t.reservationBackendLabel}<select id="reservation-backend-select" value={values.reservation_backend} onChange={(e) => onChangeValues({ reservation_backend: e.target.value as RunFormValues['reservation_backend'] })} className={inputClass}>{['auto', 'native', 'python_fallback'].map((backend) => <option key={backend}>{backend}</option>)}</select></label>
            <label className={fieldClass}>{(lang === 'zh' ? '扰动配置' : 'Disturbance profile')}<select id="f2-disturbance-profile" value={values.f2_disturbance_profile} onChange={(e) => onChangeValues({ f2_disturbance_profile: e.target.value as 'nominal' | 'perturbed' })} className={inputClass}><option value="nominal">nominal</option><option value="perturbed">perturbed</option></select></label>
            <label className={fieldClass}>{t.horizonLabel}<input id="max_steps" aria-label={t.horizonLabel} type="number" min="100" max="400000" required value={values.max_steps} onChange={(e) => onChangeValues({ max_steps: e.target.valueAsNumber, max_steps_overridden: true })} className={inputClass} /></label>
          </div>
          <div className="rounded-md border border-slate-200 bg-slate-50 p-1.5 flex flex-col gap-1">
            <span className="text-[10px] font-bold text-slate-700">{t.apiTokenLabel}</span>
            <div className="flex items-center gap-1">
              <input
                id="api-token"
                type="password"
                autoComplete="off"
                spellCheck={false}
                value={apiTokenValue}
                placeholder={t.apiTokenPlaceholder}
                onChange={(e) => {
                  setApiTokenValue(e.target.value);
                  setTokenStatus('idle');
                }}
                className={`${inputClass} flex-1`}
              />
              <button
                id="save-api-token"
                type="button"
                onClick={saveApiToken}
                className="rounded border border-sky-300 bg-sky-50 px-1.5 py-1 text-[10px] font-semibold text-sky-800 hover:bg-sky-100 cursor-pointer"
              >
                {t.apiTokenSave}
              </button>
              <button
                id="clear-api-token"
                type="button"
                onClick={clearToken}
                className="rounded border border-slate-300 bg-white px-1.5 py-1 text-[10px] font-semibold text-slate-700 hover:bg-slate-100 cursor-pointer"
              >
                {t.apiTokenClear}
              </button>
            </div>
            <small className="text-[9px] leading-snug text-slate-500">
              {tokenStatus === 'saved' ? t.apiTokenSaved : t.apiTokenHint}
            </small>
          </div>
        </details>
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

        {/* Exports — authenticated fetch, never persists a 401/403 JSON body */}
        <button
          id="export-tasks"
          type="button"
          hidden={!showLegacyExport}
          disabled={exportBusy !== null || !sessionId}
          onClick={() => handleExport('tasks')}
          className="inline-flex items-center justify-center gap-1.5 py-1.5 px-2.5 rounded-md text-[11px] font-semibold bg-emerald-50 border border-emerald-300 text-emerald-800 hover:bg-emerald-100 disabled:opacity-45 cursor-pointer transition"
        >
          <Download className="w-3.5 h-3.5" />
          {t.downloadCsv}
        </button>

        <button
          id="export-audit"
          type="button"
          hidden={!showAuditExport}
          disabled={exportBusy !== null || !sessionId}
          onClick={() => handleExport('audit')}
          className="inline-flex items-center justify-center gap-1.5 py-1.5 px-2.5 rounded-md text-[11px] font-semibold bg-sky-50 border border-sky-300 text-sky-800 hover:bg-sky-100 disabled:opacity-45 cursor-pointer transition"
        >
          <FileJson className="w-3.5 h-3.5" />
          {t.exportAuditBundle}
        </button>

        {exportError && (
          <p role="alert" className="text-[10px] leading-snug text-rose-700 break-words">
            {t.exportFailed} · {exportError}
          </p>
        )}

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
