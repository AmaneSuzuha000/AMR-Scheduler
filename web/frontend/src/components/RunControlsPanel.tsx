import { useEffect, useState } from 'react';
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
  FramePayload,
  Lang,
  LayoutVariant,
  MapData,
  MapNode,
  ScenarioEntry,
  ResearchRunOptions,
  FixedAuthority,
  FixedLayoutFlags,
  ScenarioTier,
  UrgentOptions,
  SimulatorMode,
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
  g4_parallel_bays?: boolean;
  non_nested_fleet?: boolean;
  dispatch_chaining?: boolean;
  escrow_gated?: boolean;
  physical_feedback?: boolean;
  realistic_g4?: boolean;
}

interface RunControlsPanelProps {
  t: Dictionary;
  lang: Lang;
  config: ConsoleConfig | null;
  scenarios: ScenarioEntry[];
  values: RunFormValues;
  onChangeValues: (patch: Partial<RunFormValues>) => void;
  onLayoutChange: (layout: string, simulator: SimulatorMode, variant?: LayoutVariant) => void;
  busy: boolean;
  sessionId: string | null;
  lifecycle: string | null;
  connection: ConnectionState;
  frame: FramePayload | null;
  map: MapData | null;
  hasSimulation: boolean;
  simulationIsLegacy: boolean;
  selectedNode: MapNode | null;
  controlMessage: string;
  onStart: () => void;
  onPause: () => void;
  onResume: () => void;
  onStop: () => void;
  onApplySpeed: () => void;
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

const LEGACY_LAYOUTS = new Set(['workshop', 'ring', 'grid', 'hub']);
const FLEET_PRESETS = [16, 32, 64, 128];

export function RunControlsPanel({
  t,
  lang,
  config,
  scenarios,
  values,
  onChangeValues,
  onLayoutChange,
  busy,
  sessionId,
  lifecycle,
  connection,
  frame,
  map,
  hasSimulation,
  simulationIsLegacy,
  selectedNode,
  controlMessage,
  onStart,
  onPause,
  onResume,
  onStop,
  onApplySpeed,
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
    mode === 'SIMULATION_LIVE' && simulationIsLegacy && (lifecycle === 'finished' || lifecycle === 'stopped');
  const showAuditExport = Boolean(sessionId && frame && !simulationIsLegacy);
  const showFaultPanel = Boolean(onInjectFault && mode === 'SIMULATION_LIVE' && !simulationIsLegacy);

  const scenario = scenarios.find((s) => s.scenario_id === values.layout);
  const ie = ieCopy(lang);
  const canLaunch = legacy || !values.layout.startsWith('custom:') || scenario?.supported_modes.includes('SIMULATION_LIVE');
  const fixedDisabled = !scenario?.supported_modes.includes('fixed_layout_fleet') || values.layout_variant !== 'L0_frozen';
  const authority = values.authority_level ?? 'A0_FIXED_STRICT';
  const resetFixed = { authority_level: 'A0_FIXED_STRICT', enable_smart_chaining: false,
    enable_fixed_layout_convoy: false, enable_a1_traffic_org: false, fixed_layout_contract: false } as const;
  const limits = config?.limits;
  const research = frame?.state?.rf_mars;
  const onlineAudit = frame?.online_crc_lns_audit;
  const recoveryAudit = frame?.dynamic_recovery_audit;
  const allowedWhatIf = values.layout === 'railway03_slp';
  const traffic = research?.event_time_accounting;
  const lockWaits = new Map<string, number>();
  for (const shift of traffic?.selected_plan_incremental_shift_s ?? []) {
    lockWaits.set(shift.resource, (lockWaits.get(shift.resource) ?? 0) + shift.seconds);
  }
  const busiestLocks = [...lockWaits].sort(([a, left], [b, right]) => right - left || a.localeCompare(b)).slice(0, 10);
  const percent = (n?: number | null) => n == null ? '—' : `${(100 * n).toFixed(1)}%`;
  const seconds = (n?: number | null) => n == null ? '—' : `${n.toFixed(0)} s`;

  const handleSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    onStart();
  };

  return (
    <section
      id="run-controls"
      aria-labelledby="run-title"
      className="flex flex-col gap-2 pb-2.5 border-b border-slate-200"
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Sliders className="w-3.5 h-3.5 text-sky-600" />
          <h2 id="run-title" className="text-[12px] font-bold tracking-wide text-slate-800 uppercase">
            {t.runControlsTitle}
          </h2>
        </div>
        <span className="text-[10px] font-mono-num font-semibold px-1.5 py-0.5 rounded bg-sky-50 text-sky-700 border border-sky-200">
          {values.simulator === 'unified' ? 'RF-MARS' : 'LEGACY'}
        </span>
      </div>

      <form id="run-form" onSubmit={handleSubmit} className="flex flex-col gap-2">
        {/* Scenario selector */}
        <label id="layout-field" className="flex flex-col gap-0.5">
          <span className="text-[11px] font-medium text-slate-600">{t.layoutLabel}</span>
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
              onChangeValues({ ...resetFixed, layout: nextLayout, layout_variant: variant,
                ...(nextLayout.startsWith('custom:') ? { model_preset: 'custom', physical_feedback: false,
                  n_agvs: Math.max(1, Math.min(values.n_agvs, entry?.authored_parking_slots ?? 1)) } as const : {}),
                ...(isRailway ? { model_preset: 'M2-Std', kitting_mode: 'HYBRID_KITTING' } : {}),
              });
              onLayoutChange(nextLayout, values.simulator, variant);
            }}
            className="scada-input px-2.5 py-1.5 text-[12px] font-mono-num"
          >
            {legacy && <option value="workshop">{scenarioDisplayName('workshop', lang)}</option>}
            {scenarios.length === 0 && !legacy && <option value="MAP01_v2">MAP01_v2</option>}
            {(Object.entries(t.maps.scenarioTiers) as [ScenarioTier, string][]).map(([tier, name]) => {
              const group = scenarios.filter((s) => s.tier === tier && (!legacy || LEGACY_LAYOUTS.has(s.scenario_id)));
              return group.length ? <optgroup key={tier} label={name}>
                {group.map((sc) => <option key={sc.scenario_id} value={sc.scenario_id}>
                  {`${scenarioDisplayName(sc.scenario_id, lang)} · ${sc.maturity ?? '—'} · ${sc.authored_parking_slots} ${t.maps.slots}`}
                </option>)}
              </optgroup> : null;
            })}
          </select>
        </label>

        {/* Simulator mode */}
        <label className="flex flex-col gap-0.5">
          <span className="text-[11px] font-medium text-slate-600">{t.simulatorLabel}</span>
          <select
            id="simulator"
            aria-label={t.simulatorLabel}
            value={values.simulator}
            onChange={(e) => {
              const nextSim = e.target.value as SimulatorMode;
              const nextLayout =
                nextSim === 'legacy' && !LEGACY_LAYOUTS.has(values.layout)
                  ? 'workshop'
                  : nextSim === 'unified' && values.layout === 'workshop' ? 'MAP01_v2' : values.layout;
              const variant = nextSim === 'legacy' ? 'L0_frozen' : values.layout_variant;
              onChangeValues({ ...resetFixed, simulator: nextSim, layout: nextLayout, layout_variant: variant });
              onLayoutChange(nextLayout, nextSim, variant);
            }}
            className="scada-input px-2.5 py-1.5 text-[12px]"
          >
            <option value="unified">{t.simUnified}</option>
            <option value="legacy">{t.simLegacy}</option>
          </select>
        </label>

        {!legacy && <fieldset id="fixed-layout-controls" disabled={fixedDisabled}
          title={fixedDisabled ? t.maps.safetyHint : undefined} className="grid gap-1.5 rounded-lg border border-sky-200 bg-sky-50/60 px-2.5 pb-2.5 disabled:opacity-65">
          <legend className="px-1 text-[10px] font-bold tracking-wide text-sky-800">{t.maps.trackA} · B0–B5</legend>
          <label className="grid gap-0.5 text-[11px] font-semibold text-slate-700">
            {t.maps.authority}
            <select id="fixed-authority" className="scada-input px-2 py-1 text-[11px]" value={authority}
              onChange={(event) => {
                const next = event.target.value as FixedAuthority;
                onChangeValues({ authority_level: next, enable_a1_traffic_org: next === 'A1_FIXED_TRAFFIC_ORG' && values.enable_a1_traffic_org,
                  enable_fixed_layout_convoy: next === 'A0_FIXED_STRICT' && values.enable_fixed_layout_convoy });
              }}>
              <option value="A0_FIXED_STRICT">{t.maps.authorityNames.A0_FIXED_STRICT}</option>
              <option value="A1_FIXED_TRAFFIC_ORG">{t.maps.authorityNames.A1_FIXED_TRAFFIC_ORG}</option>
            </select>
          </label>
          {([
            ['enable_smart_chaining', t.maps.b1], ['enable_fixed_layout_convoy', t.maps.b2], ['enable_a1_traffic_org', t.maps.b5],
          ] as const).map(([key, label]) => <label key={key} className="flex items-center gap-2 text-[11px] text-slate-700">
            <input type="checkbox" checked={Boolean(values[key])} className="accent-sky-700"
              onChange={(event) => {
                const checked = event.target.checked;
                onChangeValues({ [key]: checked, ...(key === 'enable_a1_traffic_org' && checked
                  ? { authority_level: 'A1_FIXED_TRAFFIC_ORG', enable_fixed_layout_convoy: false } as const
                  : key === 'enable_fixed_layout_convoy' && checked
                    ? { authority_level: 'A0_FIXED_STRICT', enable_a1_traffic_org: false } as const : {}) });
              }} />{label}
          </label>)}
          {fixedDisabled && <span className="text-[10px] text-slate-600">{t.maps.safetyHint}</span>}
        </fieldset>}
        {!canLaunch && <p role="status" className="text-xs text-amber-800">{t.maps.noSession}</p>}
        {canLaunch && values.layout.startsWith('custom:') && !(scenario?.supported_modes.includes('M2-Std')) && <p className="text-xs text-sky-800">{t.maps.fleetProbe}</p>}

        {!legacy && <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-2.5">
          <label className="flex flex-col gap-1">
            <span className="text-[11px] font-semibold text-slate-700">{t.whatIfLayout}</span>
            <select id="layout-variant" aria-label={t.whatIfLayout} aria-describedby="what-if-hint"
              value={values.layout_variant ?? 'L0_frozen'} disabled={!allowedWhatIf}
              onChange={(event) => {
                const variant = event.target.value as LayoutVariant;
                onChangeValues({ ...resetFixed, layout_variant: variant });
                onLayoutChange(values.layout, values.simulator, variant);
              }} className="scada-input px-2 py-1.5 text-[11px]">
              {(config?.codesign_levels ?? CODESIGN_LEVELS).map((level) => <option key={level} value={level}>
                {level === 'L0_frozen' ? `L0 · ${t.defaultLayout}` : `${level.slice(0, 2)} · ${t.layoutNames[level]}`}
              </option>)}
            </select>
          </label>
          <p id="what-if-hint" className="mt-1 text-[10px] text-slate-600">{allowedWhatIf ? t.whatIfHint : t.whatIfRailwayHint}</p>
          <fieldset className="mt-2 grid gap-1 border-t border-slate-200 pt-1">
            <legend className="pr-1 text-[11px] font-semibold text-slate-700">{t.optInResearchControls}</legend>
            {([
              ['enable_online_crc_lns', t.onlineCrcLns],
              ['enable_dynamic_recovery', t.dynamicRecovery],
            ] as const).map(([field, label]) => <label key={field} className="flex items-center gap-2 text-[11px] text-slate-700">
              <input type="checkbox" className="accent-sky-700" checked={Boolean(values[field])}
                onChange={(event) => onChangeValues({ [field]: event.target.checked })} />
              {label}
            </label>)}
            <label className="flex items-center gap-2 text-[11px] text-slate-700" title={ie.governorHelp}>
              <input id="enable-core-sched-joint" type="checkbox" className="accent-sky-700" checked={Boolean(values.enable_core_sched_joint)}
                onChange={(event) => onChangeValues({ enable_core_sched_joint: event.target.checked })} />
              {ie.governor}
            </label>
          </fieldset>
        </div>}

        {frame?.layout_variant && mode !== 'PHYSICAL_F3_DEFERRED' && (
          <section id="research-run-audit" className="rounded-lg border border-sky-200 bg-sky-50/70 p-2.5 text-[11px] text-slate-700">
            <h3 className="mb-1 font-bold text-slate-800">{mode === 'OFFLINE_REPLAY' ? t.recordedRunSettings : t.activeRunSettings}</h3>
            <dl className="grid grid-cols-[1fr_auto] gap-x-2 gap-y-0.5 [&>dd]:text-right [&>dd]:font-mono-num">
              <dt>{t.layoutLabel}</dt><dd>{t.layoutNames[frame.layout_variant]}</dd>
              <dt>{t.onlineCrcLns}</dt><dd>{frame.enable_online_crc_lns ? t.enabled : t.disabled}</dd>
              <dt>{t.dynamicRecovery}</dt><dd>{frame.enable_dynamic_recovery ? t.enabled : t.disabled}</dd>
              {frame.core_sched_joint?.enabled && <>
                <dt>{ie.deferrals}</dt><dd data-core-deferrals>{frame.core_sched_joint.home_dispatch_deferrals}</dd>
                <dt>{ie.wait}</dt><dd data-core-wait>{(100 * frame.core_sched_joint.wait_share).toFixed(1)}%</dd>
              </>}
              {onlineAudit?.enabled && <>
                <dt>{t.replans}</dt><dd>{onlineAudit.replans}</dd>
                <dt>{t.maxReplanMs}</dt><dd>{onlineAudit.max_replan_ms?.toFixed(2)}</dd>
              </>}
              {recoveryAudit?.enabled && <>
                <dt>{t.selectiveDeferrals}</dt><dd>{recoveryAudit.selective_deferrals}</dd>
                <dt>{t.healthyBypasses}</dt><dd>{recoveryAudit.healthy_bypasses}</dd>
                <dt>{t.reworkActivations}</dt><dd>{recoveryAudit.rework_surge_activations}</dd>
              </>}
            </dl>
          </section>
        )}

        {/* Numeric 2x2 grid */}
        <div className="grid grid-cols-2 gap-2">
          <label className="flex flex-col gap-0.5">
            <span className="text-[11px] font-medium text-slate-600">{t.agvsLabel}</span>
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
              className="scada-input px-2 py-1 text-[12px] font-mono-num"
            />
          </label>

          <label className="flex flex-col gap-0.5">
            <span className="text-[11px] font-medium text-slate-600">{t.wagonsTasksLabel}</span>
            <input
              id="n_tasks"
              type="number"
              aria-label={t.wagonsTasksLabel}
              min={limits?.n_tasks.minimum ?? 1}
              max={limits?.n_tasks.maximum ?? 500}
              step={1}
              required
              value={Number.isFinite(values.n_tasks) ? values.n_tasks : ''}
              onChange={(e) => onChangeValues({ n_tasks: e.target.valueAsNumber })}
              className="scada-input px-2 py-1 text-[12px] font-mono-num"
            />
          </label>
        </div>

        {/* Fleet quick-preset pills */}
        {!legacy && (
          <div className="flex items-center gap-1">
            {FLEET_PRESETS.map((n) => (
              <button
                key={n}
                type="button"
                onClick={() => onChangeValues({ n_agvs: n })}
                className={`flex-1 py-0.5 rounded text-[10.5px] font-mono-num border transition cursor-pointer ${
                  values.n_agvs === n
                    ? 'bg-sky-50 border-sky-400 text-sky-800 font-bold'
                    : 'bg-slate-50 border-slate-200 text-slate-600 hover:text-slate-900 hover:border-slate-300'
                }`}
              >
                {n}
              </button>
            ))}
          </div>
        )}

        {/* Shift & Kitting */}
        <div className="grid grid-cols-[84px_minmax(0,1fr)] gap-2">
          <label className="flex flex-col gap-0.5">
            <span className="text-[11px] font-medium text-slate-600">{t.shiftPresetLabel}</span>
            <select
              id="shift-hours"
              aria-label={t.shiftPresetLabel}
              required
              disabled={legacy}
              value={values.shift_hours}
              onChange={(e) => onChangeValues({ shift_hours: Number(e.target.value) })}
              className="scada-input px-2 py-1 text-[12px] font-mono-num"
            >
              {(config?.shift_presets ?? [8, 16, 20, 24]).map((h) => (
                <option key={h} value={h}>
                  {h}h
                </option>
              ))}
            </select>
          </label>

          <label className="flex flex-col gap-0.5">
            <span className="text-[11px] font-medium text-slate-600">{t.kittingLabel}</span>
            <select
              id="kitting-mode"
              aria-label={t.kittingLabel}
              required
              disabled={legacy}
              value={values.kitting_mode}
              onChange={(e) => onChangeValues({ kitting_mode: e.target.value })}
              className="scada-input px-2 py-1 text-[11.5px] font-mono-num"
            >
              {(config?.kitting_modes ?? ['SERIAL_MATCHED', 'INTERCHANGEABLE_POOL']).map((m) => (
                <option key={m} value={m}>
                  {kittingDisplayName(m, lang)}
                </option>
              ))}
            </select>
          </label>
        </div>

        {/* Speed & Horizon */}
        <div className="grid grid-cols-2 gap-2">
          <label className="flex flex-col gap-0.5">
            <span className="text-[11px] font-medium text-slate-600">{t.speedLabel}</span>
            <input
              id="speed"
              type="number"
              aria-label={t.speedLabel}
              min={limits?.speed.minimum ?? 0}
              max={limits?.speed.maximum ?? 100000}
              step="any"
              required
              value={Number.isFinite(values.speed) ? values.speed : ''}
              onChange={(e) => onChangeValues({ speed: e.target.valueAsNumber })}
              className="scada-input px-2 py-1 text-[12px] font-mono-num"
            />
          </label>

          <label className="flex flex-col gap-0.5">
            <span className="text-[11px] font-medium text-slate-600">{t.horizonLabel}</span>
            <input
              id="max_steps"
              type="number"
              aria-label={t.horizonLabel}
              min={limits?.max_steps.minimum ?? 60}
              max={limits?.max_steps.maximum ?? 200000}
              step={1}
              required
              value={Number.isFinite(values.max_steps) ? values.max_steps : ''}
              onChange={(e) => onChangeValues({ max_steps: e.target.valueAsNumber })}
              className="scada-input px-2 py-1 text-[12px] font-mono-num"
            />
          </label>
        </div>

        {!legacy && (
          <details className="rounded-lg border border-slate-200 bg-slate-50/75 px-2.5 py-1.5">
            <summary className="cursor-pointer text-[11px] font-semibold text-slate-700">{t.researchControls}</summary>
            <div className="grid grid-cols-2 gap-2 pt-2 text-[11px] text-slate-700">
              <label className="flex flex-col gap-1">
                {t.releaseProfile}
                <select className="scada-input" value={values.release_policy ?? 'static'}
                  onChange={(e) => onChangeValues({ release_policy: e.target.value })}>
                  <option value="static">{t.releaseSingleWave}</option>
                  {(config?.research_release_policies ?? []).map((p) => <option key={p}>{p}</option>)}
                </select>
              </label>
              <label className="flex flex-col gap-1">
                {t.shiftDays}
                <input className="scada-input" type="number" min={1} max={4} step={1} value={values.shift_days ?? 1}
                  onChange={(e) => onChangeValues({ shift_days: e.target.valueAsNumber || 1 })} />
              </label>
              <label className="flex flex-col gap-1">
                {t.repairMix}
                <select className="scada-input" value={values.repair_class_mix ?? ''}
                  onChange={(e) => onChangeValues({ repair_class_mix: e.target.value || null })}>
                  <option value="">{t.researchDefault}</option>
                  {['standard', 'balanced', 'heavy_peak'].map((p) => <option key={p}>{p}</option>)}
                </select>
              </label>
              <label className="flex flex-col gap-1">
                {t.stationPriority}
                <select className="scada-input" value={values.station_priority_mode ?? 'fifo'}
                  onChange={(e) => onChangeValues({ station_priority_mode: e.target.value })}>
                  {['fifo', 'edd', 'spt', 'cr', 'bottleneck_slack', 'coupled_lookahead'].map((p) => <option key={p}>{p}</option>)}
                </select>
              </label>
              {([
                ['enable_hj_coopt', 'HJ-CoOpt'],
                ['enable_traffic_production_feedback', t.trafficFeedback],
                ['work_budget_matched', t.matchedWork],
                ['enable_commitment_preemption', t.commitmentPreemption],
              ] as const).map(([key, label]) => (
                <label key={key} className="col-span-2 flex items-center gap-1.5">
                  <input type="checkbox" checked={values[key] ?? false}
                    onChange={(e) => onChangeValues({ [key]: e.target.checked })} />
                  {label}
                </label>
              ))}
            </div>
            <fieldset className="mt-2 border-t border-slate-200 pt-1 text-[11px] text-slate-600">
              <legend>{t.urgentOptions}</legend>
                <div className="grid grid-cols-2 gap-1 pt-1">
                  <label className="flex flex-col">
                    {t.urgentComponent}
                    <select className="scada-input" value={urgent.component ?? 'brake_valve'}
                      onChange={(e) => setUrgent({ ...urgent, component: e.target.value })}>
                      {['brake_valve', 'bogie', 'wheelset', 'coupler'].map((c) => <option key={c}>{c}</option>)}
                    </select>
                  </label>
                  <label className="flex flex-col">
                    {t.urgentJob}
                    <input className="scada-input" type="number" min={0} step={1} value={urgent.existing_job_id ?? ''}
                      onChange={(e) => setUrgent({ ...urgent, existing_job_id: e.target.value ? e.target.valueAsNumber : undefined })} />
                  </label>
                  <label className="flex flex-col">
                    {t.urgentWagon}
                    <input className="scada-input" type="number" min={0} step={1} value={urgent.wagon_id ?? ''}
                      onChange={(e) => setUrgent({ ...urgent, wagon_id: e.target.value ? e.target.valueAsNumber : undefined })} />
                  </label>
                  <label className="flex flex-col">
                    {t.urgentPreempt}
                    <select className="scada-input" value={String(urgent.allow_preempt_unpicked ?? '')}
                      onChange={(e) => setUrgent({ ...urgent, allow_preempt_unpicked: e.target.value ? e.target.value === 'true' : undefined })}>
                      <option value="">{t.researchDefault}</option>
                      <option value="true">{t.researchAllow}</option>
                      <option value="false">{t.researchDisallow}</option>
                    </select>
                  </label>
                </div>
            </fieldset>
            {traffic && (
              <dl className="mt-2 grid grid-cols-[1fr_auto] gap-1 border-t border-slate-200 pt-2 text-[11px]">
                <dt>{t.trafficPeaks}</dt><dd>{traffic.peak_traveling_agvs} / {traffic.peak_busy_agvs}</dd>
                <dt>{t.trafficWait}</dt><dd>{seconds(traffic.waiting_reservation_s)} / {percent(traffic.reservation_wait_share)}</dd>
                {busiestLocks.map(([resource, waiting]) => (
                  <div key={resource} className="contents">
                    <dt className="break-all">{resource}</dt><dd>{seconds(waiting)}</dd>
                  </div>
                ))}
              </dl>
            )}
            {research?.effective_transport_ratio !== undefined && (
              <dl className="mt-2 grid grid-cols-[1fr_auto] gap-1 border-t border-slate-200 pt-2 text-[11px]">
                <dt>{t.kpiDisassembly}</dt><dd>{percent(research.within_3h_from_disassembly_ratio)} / {seconds(research.mean_turnaround_from_disassembly_s)}</dd>
                <dt>{t.kpiArrival}</dt><dd>{percent(research.within_3h_from_arrival_ratio)} / {seconds(research.restricted_turnaround_from_arrival_s)}</dd>
                <dt>{t.kpiConcurrency}</dt><dd>{research.active_concurrent_agvs} / {research.peak_concurrent_agvs}</dd>
                <dt>{t.kpiTransport}</dt><dd>{percent(research.effective_transport_ratio)}</dd>
                <dt>{t.kpiPreemption}</dt><dd>{research.commitment_audit?.preempt_accepted ?? 0} / {research.commitment_audit?.preempt_attempts ?? 0}</dd>
              </dl>
            )}
          </details>
        )}

        {/* Spatiotemporal Traffic Planner Mode (v2.9.0 T0-T6) */}
        {!legacy && (() => {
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
            <label className="flex flex-col gap-0.5">
              <div className="flex items-center justify-between gap-1.5">
                <span className="text-[11px] font-medium text-slate-600">{t.trafficPlanner}</span>
                {activeTrafficMode === 'T6_sgm_memir' && (
                  <span className="px-1.5 py-0.2 rounded text-[9.5px] font-mono-num font-bold bg-indigo-50 text-indigo-700 border border-indigo-200">
                    SGM-MEMIR
                  </span>
                )}
              </div>
              <select
                id="traffic-planner-mode"
                name="traffic_planner_mode"
                aria-label={t.trafficPlanner}
                title={selectedTrafficInfo.tooltip}
                value={activeTrafficMode}
                onChange={(e) => onChangeValues({ traffic_planner_mode: e.target.value })}
                className="scada-input px-2 py-1 text-[11.5px] font-mono-num"
              >
                {trafficModes.map((mode) => {
                  const info = trafficPlannerOptionInfo(mode, lang);
                  return (
                    <option key={mode} value={mode} title={info.tooltip}>
                      {info.label}
                    </option>
                  );
                })}
              </select>
              <span className="text-[10px] text-slate-500 leading-tight" title={selectedTrafficInfo.tooltip}>
                {selectedTrafficInfo.tooltip}
              </span>
            </label>
          );
        })()}

        {/* Model Operational Preset (v2.5.1) */}
        {!legacy && (
          <label className="flex flex-col gap-0.5">
            <span className="text-[11px] font-medium text-slate-600">{t.modelPresetLabel}</span>
            <select
              id="model-preset"
              aria-label={t.modelPresetLabel}
              value={values.model_preset ?? 'custom'}
              disabled={values.layout.startsWith('custom:') && !scenario?.supported_modes.includes('M2-Std')}
              onChange={(e) => {
                const next = e.target.value as 'custom' | 'M2-Std' | 'M2-Ext' | 'M2-Lite';
                if (next === 'custom') {
                  onChangeValues({ model_preset: 'custom' });
                } else {
                  onChangeValues({
                    model_preset: next,
                    kitting_mode: 'HYBRID_KITTING',
                    g4_parallel_bays: true,
                    non_nested_fleet: true,
                    dispatch_chaining: true,
                    escrow_gated: true,
                    physical_feedback: true,
                    realistic_g4: true,
                  });
                }
              }}
              className="scada-input px-2 py-1 text-[11.5px] font-mono-num"
            >
              <option value="custom">{t.modelPresetCustom}</option>
              {(config?.model_presets ?? [
                { id: 'M2-Std', label_zh: 'M2-Std（正式默认验收基准）', label_en: 'M2-Std (Canonical Default)' },
                { id: 'M2-Ext', label_zh: 'M2-Ext（嵌套转向架-轮轴研究）', label_en: 'M2-Ext (Nested Research)' },
                { id: 'M2-Lite', label_zh: 'M2-Lite（轻量历史回归）', label_en: 'M2-Lite (Legacy WMS)' },
              ]).map((p) => (
                <option key={p.id} value={p.id} disabled={values.layout.startsWith('custom:') && !scenario?.supported_modes.includes(p.id)}>
                  {lang === 'zh' ? p.label_zh : p.label_en}
                </option>
              ))}
            </select>
          </label>
        )}

        {/* v2.4.0 High-Takt & Physical Feedback Options */}
        {!legacy && (
          <details className="rounded-lg border border-slate-200 bg-slate-50/75 px-2.5 py-1.5">
            <summary className="text-[11px] font-semibold text-slate-700 cursor-pointer select-none">
              {t.highTaktOptionsTitle}
            </summary>
            <div className="mt-1.5 grid grid-cols-1 gap-1 text-[11px] text-slate-700">
              {(
                [
                  ['g4_parallel_bays', t.g4ParallelBaysOpt],
                  ['non_nested_fleet', t.nonNestedFleetOpt],
                  ['dispatch_chaining', t.dispatchChainingOpt],
                  ['escrow_gated', t.escrowGatedOpt],
                  ['physical_feedback', t.physicalFeedbackOpt],
                  ['realistic_g4', t.realisticG4Opt],
                ] as const
              ).map(([field, label]) => (
                <label key={field} className="inline-flex items-center gap-1.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={Boolean(values[field])}
                    onChange={(e) => onChangeValues({ [field]: e.target.checked })}
                    className="rounded border-slate-300 text-sky-600"
                  />
                  <span>{label}</span>
                </label>
              ))}
            </div>
          </details>
        )}

        {/* Primary Action Strip */}
        <div className="grid grid-cols-4 gap-1 pt-0.5">
          <button
            id="start"
            type="submit"
            disabled={busy || !config || !canLaunch}
            className="col-span-4 inline-flex items-center justify-center gap-1.5 py-1.5 px-3 rounded-lg text-[12px] font-semibold bg-gradient-to-r from-sky-600 to-cyan-600 text-white shadow-sm hover:from-sky-500 hover:to-cyan-500 active:scale-[0.99] disabled:opacity-45 cursor-pointer transition"
          >
            <Play className="w-3.5 h-3.5 fill-current" />
            {t.start}
          </button>

          <button
            id="pause"
            type="button"
            disabled={busy || lifecycle !== 'running'}
            onClick={onPause}
            className="inline-flex items-center justify-center gap-1 py-1 px-1.5 rounded-md text-[11px] font-medium bg-white border border-slate-300 text-slate-700 hover:border-amber-500 hover:text-amber-700 hover:bg-amber-50 disabled:opacity-40 cursor-pointer transition"
          >
            <Pause className="w-3 h-3 shrink-0" />
            <span className="truncate">{t.pause}</span>
          </button>

          <button
            id="resume"
            type="button"
            disabled={busy || lifecycle !== 'paused' || connection !== 'connected'}
            onClick={onResume}
            className="inline-flex items-center justify-center gap-1 py-1 px-1.5 rounded-md text-[11px] font-medium bg-white border border-slate-300 text-slate-700 hover:border-emerald-500 hover:text-emerald-700 hover:bg-emerald-50 disabled:opacity-40 cursor-pointer transition"
          >
            <RotateCcw className="w-3 h-3 shrink-0" />
            <span className="truncate">{t.resume}</span>
          </button>

          <button
            id="stop"
            type="button"
            disabled={busy || !active}
            onClick={onStop}
            className="inline-flex items-center justify-center gap-1 py-1 px-1.5 rounded-md text-[11px] font-medium bg-white border border-slate-300 text-slate-700 hover:border-rose-500 hover:text-rose-700 hover:bg-rose-50 disabled:opacity-40 cursor-pointer transition"
          >
            <Square className="w-3 h-3 shrink-0" />
            <span className="truncate">{t.stop}</span>
          </button>

          <button
            id="apply-speed"
            type="button"
            disabled={busy || !active}
            onClick={onApplySpeed}
            className="inline-flex items-center justify-center gap-1 py-1 px-1.5 rounded-md text-[11px] font-medium bg-white border border-slate-300 text-slate-700 hover:border-sky-500 hover:text-sky-700 hover:bg-sky-50 disabled:opacity-40 cursor-pointer transition"
          >
            <FastForward className="w-3 h-3 shrink-0" />
            <span className="truncate">{t.setSpeed}</span>
          </button>
        </div>
      </form>

      {/* Source Mode Switching */}
      <div className="flex flex-wrap gap-1.5 pt-1 border-t border-slate-200/80">
        <button
          id="replay"
          type="button"
          disabled={busy || !hasSimulation || mode === 'OFFLINE_REPLAY'}
          onClick={onReplay}
          className="flex-1 inline-flex items-center justify-center gap-1.5 py-1.5 px-2 rounded-md text-[11px] font-semibold bg-indigo-50 border border-indigo-200 text-indigo-700 hover:bg-indigo-100 disabled:opacity-40 cursor-pointer transition"
        >
          <History className="w-3 h-3" />
          {t.replayRecording}
        </button>

        <button
          id="physical"
          type="button"
          disabled={busy || !config || mode === 'PHYSICAL_F3_DEFERRED' || (map?.scenario_id ?? values.layout).startsWith('custom:')}
          onClick={onPhysical}
          className="flex-1 inline-flex items-center justify-center gap-1.5 py-1.5 px-2 rounded-md text-[11px] font-semibold bg-amber-50 border border-amber-200 text-amber-800 hover:bg-amber-100 disabled:opacity-40 cursor-pointer transition"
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
          className="w-full inline-flex items-center justify-center gap-1.5 py-1.5 px-2 rounded-md text-[11px] font-semibold bg-emerald-50 border border-emerald-300 text-emerald-800 hover:bg-emerald-100 disabled:opacity-40 cursor-pointer transition"
        >
          <RotateCcw className="w-3 h-3" />
          {t.returnToSim}
        </button>
      </div>

      {/* Legacy CSV Export */}
      <a
        id="export-tasks"
        hidden={!showLegacyExport}
        href={sessionId ? `/api/runs/${encodeURIComponent(sessionId)}/export?kind=tasks` : '#'}
        download={sessionId ? `${sessionId}_tasks.csv` : undefined}
        className="inline-flex items-center justify-center gap-1.5 py-1.5 px-2.5 rounded-md text-[11.5px] font-semibold bg-emerald-50 border border-emerald-300 text-emerald-800 hover:bg-emerald-100 transition"
      >
        <Download className="w-3.5 h-3.5" />
        {t.downloadCsv}
      </a>

      {/* Unified Verifiable Audit Bundle JSON Export */}
      <a
        id="export-audit"
        hidden={!showAuditExport}
        href={sessionId ? `/api/runs/${encodeURIComponent(sessionId)}/audit_bundle` : '#'}
        download={sessionId ? `${sessionId}_audit_bundle.json` : undefined}
        className="inline-flex items-center justify-center gap-1.5 py-1.5 px-2.5 rounded-md text-[11.5px] font-semibold bg-sky-50 border border-sky-300 text-sky-800 hover:bg-sky-100 transition"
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
        className="rounded-lg border border-amber-300 bg-amber-50/70 p-2.5 flex flex-col gap-2"
      >
        <div className="text-[11px] font-bold text-amber-800 flex items-center gap-1.5">
          <Radio className="w-3.5 h-3.5" />
          {t.bridgeTitle}
        </div>
        <div className="grid grid-cols-2 gap-2">
          <label className="flex flex-col gap-0.5">
            <span className="text-[10.5px] text-slate-600">{t.bridgeHost}</span>
            <input
              name="host"
              required
              value={bridgeHost}
              onChange={(e) => setBridgeHost(e.target.value)}
              className="scada-input px-2 py-1 text-[11.5px] font-mono-num"
            />
          </label>
          <label className="flex flex-col gap-0.5">
            <span className="text-[10.5px] text-slate-600">{t.bridgePort}</span>
            <input
              name="port"
              type="number"
              min={1}
              max={65535}
              required
              value={bridgePort}
              onChange={(e) => setBridgePort(e.target.valueAsNumber)}
              className="scada-input px-2 py-1 text-[11.5px] font-mono-num"
            />
          </label>
        </div>
        <div className="flex gap-1.5">
          <button
            id="attach-bridge"
            type="submit"
            disabled={busy}
            className="flex-1 py-1 px-2 rounded text-[11px] font-semibold bg-amber-600 text-white hover:bg-amber-500 disabled:opacity-40 cursor-pointer"
          >
            {t.attachBridge}
          </button>
          <button
            id="detach-bridge"
            type="button"
            disabled={busy}
            onClick={onDetachBridge}
            className="py-1 px-2.5 rounded text-[11px] font-medium bg-white border border-slate-300 text-slate-700 hover:bg-slate-50 disabled:opacity-40 cursor-pointer"
          >
            {t.detachBridge}
          </button>
        </div>
      </form>

      {/* Station Order & Urgent Task Dispatcher (Unified & Legacy Live) */}
      <details
        id="legacy-actions"
        hidden={!showTransportOrders}
        className="rounded-lg border border-slate-200 bg-slate-50 p-2.5"
      >
        <summary className="text-[11.5px] font-semibold text-sky-800 cursor-pointer select-none">
          {t.transportOrders}
        </summary>
        <div className="mt-2.5 flex flex-col gap-2">
          <p id="order-node" className="text-[11px] font-mono-num text-slate-700">
            {selectedNode ? `${t.selectedNodePrefix} ${selectedNode.id}` : t.selectNodeHint}
          </p>
          <button
            id="order"
            type="button"
            disabled={busy || !active || !selectedNode || frame?.session_scope === 'fleet_probe'}
            onClick={onOrderAtNode}
            className="inline-flex items-center justify-center gap-1.5 py-1.5 px-2.5 rounded-md text-[11.5px] font-semibold bg-sky-50 border border-sky-300 text-sky-800 hover:bg-sky-100 disabled:opacity-40 cursor-pointer"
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
              <span className="text-[10.5px] text-slate-600">{t.pickup}</span>
              <select
                id="pickup"
                required
                value={pickup}
                onChange={(e) => setPickup(e.target.value)}
                className="scada-input px-1.5 py-1 text-[11px] font-mono-num"
              >
                {nodes.map((n) => (
                  <option key={n.id} value={n.id}>
                    {n.id}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-0.5">
              <span className="text-[10.5px] text-slate-600">{t.dropoff}</span>
              <select
                id="dropoff"
                required
                value={dropoff}
                onChange={(e) => setDropoff(e.target.value)}
                className="scada-input px-1.5 py-1 text-[11px] font-mono-num"
              >
                {nodes.map((n) => (
                  <option key={n.id} value={n.id}>
                    {n.id}
                  </option>
                ))}
              </select>
            </label>
            <button
              id="urgent"
              type="submit"
              disabled={busy || !active}
              className="col-span-2 inline-flex items-center justify-center gap-1.5 py-1.5 px-2.5 rounded-md text-[11.5px] font-semibold bg-amber-50 border border-amber-300 text-amber-800 hover:bg-amber-100 disabled:opacity-40 cursor-pointer"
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
        className="rounded-lg border border-rose-200 bg-rose-50/40 p-2.5"
      >
        <summary className="text-[11.5px] font-semibold text-rose-800 cursor-pointer select-none flex items-center gap-1.5">
          <Bug className="w-3.5 h-3.5" />
          <span>{t.faultInjectionTitle}</span>
        </summary>
        <div className="mt-2.5 flex flex-col gap-2">
          <label className="flex items-center justify-between gap-2 text-[11px] text-slate-700">
            <span>{t.faultDurationLabel}</span>
            <input
              id="fault-duration"
              type="number"
              min={1}
              max={7200}
              value={faultDuration}
              onChange={(e) => setFaultDuration(Math.max(1, e.target.valueAsNumber || 300))}
              className="scada-input w-24 px-2 py-1 text-[11px] font-mono-num"
            />
          </label>
          <div className="grid grid-cols-2 gap-1.5">
            <button
              id="fault-lane"
              type="button"
              disabled={busy || !active}
              onClick={() => onInjectFault?.('lane_closure', selectedNode?.id ?? null, faultDuration)}
              className="py-1.5 px-2 rounded-md text-[11px] font-semibold bg-white border border-rose-300 text-rose-800 hover:bg-rose-50 disabled:opacity-40 cursor-pointer"
            >
              {t.faultLaneBtn}
            </button>
            <button
              id="fault-bay"
              type="button"
              disabled={busy || !active}
              onClick={() => onInjectFault?.('bay_outage', selectedNode?.id ?? null, faultDuration)}
              className="py-1.5 px-2 rounded-md text-[11px] font-semibold bg-white border border-rose-300 text-rose-800 hover:bg-rose-50 disabled:opacity-40 cursor-pointer"
            >
              {t.faultBayBtn}
            </button>
            <button
              id="fault-serial"
              type="button"
              disabled={busy || !active}
              onClick={() => onInjectFault?.('wrong_serial', null, faultDuration)}
              className="col-span-2 py-1.5 px-2 rounded-md text-[11px] font-semibold bg-rose-600 text-white hover:bg-rose-500 disabled:opacity-40 cursor-pointer"
            >
              {t.faultSerialBtn}
            </button>
          </div>
        </div>
      </details>

      {/* Status / Error Feedback */}
      <p
        id="control-error"
        role="status"
        className={`text-[11px] leading-snug rounded-md transition ${
          controlMessage
            ? 'px-2.5 py-1.5 bg-amber-50 border border-amber-300 text-amber-900 flex items-start gap-1.5'
            : 'min-h-[2px]'
        }`}
      >
        {controlMessage && <AlertTriangle className="w-3.5 h-3.5 text-amber-600 shrink-0 mt-0.5" />}
        <span>{controlMessage}</span>
      </p>
    </section>
  );
}
