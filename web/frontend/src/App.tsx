import { useCallback, useEffect, useRef, useState } from 'react';
import { Activity, Calculator, LayoutDashboard, MapPinned, Truck, Workflow } from 'lucide-react';
import { TopBar } from './components/TopBar';
import { FleetCanvas } from './components/FleetCanvas';
import { RunControlsPanel, type RunFormValues } from './components/RunControlsPanel';
import { ALGORITHM_ROLES, AlgorithmsPanel } from './components/AlgorithmsPanel';
import { ShiftTaktPanel } from './components/ShiftTaktPanel';
import { BottleneckPanel, CodesignStudio } from './components/BottleneckPanel';
import { HilLoopPanel } from './components/HilLoopPanel';
import { MesWmsPanel } from './components/MesWmsPanel';
import { GanttPanel } from './components/GanttPanel';
import { CustodyDrawer, type CustodyTarget } from './components/CustodyDrawer';
import { MapOnboardingPanel } from './components/MapOnboardingPanel';
import { IEWorkbenchPanel } from './components/IEWorkbenchPanel';
import { ieCopy, type Demo, type DemoId, type IETargets, type Workbench } from './lib/ie';
import { MapAuditDrawer } from './components/MapAuditDrawer';
import { apiRequest } from './lib/api';
import { DICT, initialLang } from './lib/i18n';
import type {
  ConnectionState,
  ConsoleConfig,
  DataSourceMode,
  FramePayload,
  Lang,
  LayoutVariant,
  MapData,
  MapNode,
  ScenarioEntry,
  SessionRunResult,
  SimulatorMode,
} from './lib/types';

export function App() {
  const [lang, setLang] = useState<Lang>(initialLang);
  const t = DICT[lang];
  const consoleCopy = ieCopy(lang);
  const [workbench, setWorkbench] = useState<Workbench>('overview');
  const [codesign, setCodesign] = useState(false);
  const [demos, setDemos] = useState<Demo[]>([]);
  const [activeDemo, setActiveDemo] = useState<DemoId>();
  const [iePreset, setIePreset] = useState<{ key: number; inputs: IETargets }>();
  const [abPreset, setAbPreset] = useState<{ mapId: string; start: string; goal: string }>();
  const [showcaseError, setShowcaseError] = useState('');
  const [demoBusy, setDemoBusy] = useState(false);
  const cockpit = workbench === 'overview' || workbench === 'production' || workbench === 'fleet';

  const [config, setConfig] = useState<ConsoleConfig | null>(null);
  const [scenarios, setScenarios] = useState<ScenarioEntry[]>([]);
  const [formValues, setFormValues] = useState<RunFormValues>({
    layout: 'MAP01_v2',
    layout_variant: 'L0_frozen',
    enable_online_crc_lns: false,
    enable_core_sched_joint: false,
    enable_dynamic_recovery: false,
    simulator: 'unified',
    authority_level: 'A0_FIXED_STRICT',
    model_preset: 'custom',
    n_agvs: 32,
    n_tasks: 8,
    shift_hours: 8,
    kitting_mode: 'SERIAL_MATCHED',
    speed: 180,
    max_steps: 3600,
  });
  const [algSelection, setAlgSelection] = useState<Record<string, string>>({});

  // Runtime session state
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [frame, setFrame] = useState<FramePayload | null>(null);
  const [map, setMap] = useState<MapData | null>(null);
  const [lifecycle, setLifecycle] = useState<string | null>(null);
  const [connection, setConnection] = useState<ConnectionState>('idle');
  const [busy, setBusy] = useState(false);
  const [controlMessage, setControlMessage] = useState('');
  const [selectedNode, setSelectedNode] = useState<MapNode | null>(null);
  const [custodyTarget, setCustodyTarget] = useState<CustodyTarget | null>(null);
  const [mapAuditOpen, setMapAuditOpen] = useState(false);

  // Saved live simulation for return from replay / F3 deferred
  const [savedSimulation, setSavedSimulation] = useState<SessionRunResult | null>(null);
  const [simulationIsLegacy, setSimulationIsLegacy] = useState(false);

  // Collapsible cockpit rails
  const [leftOpen, setLeftOpen] = useState(true);
  const [rightOpen, setRightOpen] = useState(true);
  const [bottomOpen, setBottomOpen] = useState(true);

  // Mutable refs for WebSocket & async race safety
  const socketRef = useRef<WebSocket | null>(null);
  const generationRef = useRef(0);
  const retryRef = useRef<number | null>(null);
  const heartbeatRef = useRef<number | null>(null);
  const lastMsgRef = useRef(0);
  const sessionRef = useRef<string | null>(null);
  const frameRef = useRef<FramePayload | null>(null);
  const connRef = useRef<ConnectionState>('idle');
  const previewReqRef = useRef(0);
  const busyRef = useRef(false);

  useEffect(() => {
    sessionRef.current = sessionId;
  }, [sessionId]);

  useEffect(() => {
    frameRef.current = frame;
  }, [frame]);

  useEffect(() => {
    connRef.current = connection;
  }, [connection]);

  useEffect(() => {
    document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
    document.title = t.appTitle;
    try {
      window.localStorage.setItem('rf_mars_lang', lang);
    } catch {
      // ignore storage restriction
    }
  }, [lang, t.appTitle]);

  const toggleLang = () => setLang((prev) => (prev === 'zh' ? 'en' : 'zh'));

  // WebSocket connector (strict single active socket + cursor preservation)
  const connectSocket = useCallback((targetSession?: string | null, afterSeq?: number | null) => {
    const sid = targetSession ?? sessionRef.current;
    if (!sid) return;
    const attempt = ++generationRef.current;
    if (retryRef.current !== null) clearTimeout(retryRef.current);
    if (heartbeatRef.current !== null) clearInterval(heartbeatRef.current);
    socketRef.current?.close();

    const nextState: ConnectionState = connRef.current === 'idle' ? 'connecting' : 'stale';
    connRef.current = nextState;
    setConnection(nextState);

    const params = new URLSearchParams({ session_id: sid });
    const apiToken = window.sessionStorage.getItem('amr_api_token');
    if (apiToken) params.set('token', apiToken);
    const seq = afterSeq ?? frameRef.current?.frame_seq;
    if (seq != null) params.set('after_frame_seq', String(seq));
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const ws = new WebSocket(`${protocol}//${window.location.host}/ws?${params}`);
    socketRef.current = ws;

    ws.addEventListener('open', () => {
      if (attempt !== generationRef.current) return;
      lastMsgRef.current = performance.now();
      ws.send('ping');
      heartbeatRef.current = window.setInterval(() => {
        if (performance.now() - lastMsgRef.current > 5500) {
          connectSocket();
        } else if (ws.readyState === WebSocket.OPEN) {
          ws.send('ping');
        }
      }, 2000);
    });

    ws.addEventListener('message', (event) => {
      if (attempt !== generationRef.current) return;
      const msg = JSON.parse(event.data) as FramePayload;
      lastMsgRef.current = performance.now();
      connRef.current = 'connected';
      setConnection('connected');
      if (msg.session_id === sessionRef.current) {
        if (msg.type === 'status' && msg.frame_seq === frameRef.current?.frame_seq) {
          setLifecycle(msg.lifecycle);
        } else if (msg.type === 'frame' || msg.type === 'snapshot') {
          if (msg.frame_seq > (frameRef.current?.frame_seq ?? -1) || msg.snapshot_reset) {
            frameRef.current = msg;
            setFrame(msg);
            setLifecycle(msg.lifecycle);
          }
        }
      }
    });

    ws.addEventListener('close', () => {
      if (attempt !== generationRef.current) return;
      if (heartbeatRef.current !== null) clearInterval(heartbeatRef.current);
      connRef.current = 'stale';
      setConnection('stale');
      retryRef.current = window.setTimeout(() => connectSocket(), 800);
    });
  }, []);

  useEffect(() => {
    const onPageHide = () => {
      generationRef.current += 1;
      if (retryRef.current !== null) clearTimeout(retryRef.current);
      if (heartbeatRef.current !== null) clearInterval(heartbeatRef.current);
      socketRef.current?.close();
    };
    const onPageShow = (event: PageTransitionEvent) => {
      if (event.persisted) connectSocket();
    };
    window.addEventListener('pagehide', onPageHide);
    window.addEventListener('pageshow', onPageShow);
    return () => {
      window.removeEventListener('pagehide', onPageHide);
      window.removeEventListener('pageshow', onPageShow);
      onPageHide();
    };
  }, [connectSocket]);

  const previewMap = useCallback(async (layoutId: string, simulatorMode: SimulatorMode, variant?: LayoutVariant) => {
    const reqId = ++previewReqRef.current;
    if (sessionRef.current || !layoutId) return;
    try {
      const nextMap = await apiRequest<MapData>('/api/map', {
        layout: layoutId,
        unified: simulatorMode === 'unified',
        layout_variant: variant,
      });
      if (reqId === previewReqRef.current && !sessionRef.current) {
        setMap(nextMap);
        setSelectedNode(null);
      }
    } catch (err) {
      if (reqId === previewReqRef.current && !sessionRef.current) {
        setControlMessage(err instanceof Error ? err.message : String(err));
      }
    }
  }, []);

  const refreshCatalog = useCallback(async () => {
    const catalog = await apiRequest<{ scenarios: ScenarioEntry[] }>('/api/scenarios/catalog');
    setScenarios(catalog.scenarios);
  }, []);

  // Initial config & scenario catalog bootstrap
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [cfg, catalog, showcase] = await Promise.all([
          apiRequest<ConsoleConfig>('/api/config'),
          apiRequest<{ scenarios: ScenarioEntry[] }>('/api/scenarios/catalog'),
          apiRequest<{ demos: Demo[] }>('/api/demos'),
        ]);
        if (cancelled) return;
        setConfig(cfg);
        setScenarios(catalog.scenarios);
        setDemos(showcase.demos);
        setFormValues((prev) => ({
          ...prev,
          layout: 'MAP01_v2',
          shift_hours: cfg.defaults.shift_hours,
          kitting_mode: cfg.defaults.kitting_mode,
        }));
        const initialAlgs: Record<string, string> = {};
        for (const spec of ALGORITHM_ROLES) {
          const match = cfg.providers.find(
            (p) =>
              p.layer === spec.layer &&
              (!spec.capability || p.capabilities.includes(spec.capability)),
          );
          if (match) initialAlgs[spec.role] = match.provider_id;
        }
        setAlgSelection(initialAlgs);
        await previewMap('MAP01_v2', 'unified');
      } catch (err) {
        if (!cancelled) {
          setControlMessage(err instanceof Error ? err.message : String(err));
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [previewMap]);

  const showSession = useCallback(
    (result: SessionRunResult) => {
      sessionRef.current = result.session_id;
      frameRef.current = result.frame;
      connRef.current = 'idle';
      setSessionId(result.session_id);
      setMap(result.map);
      setSelectedNode(null);
      setFrame(result.frame);
      setLifecycle(result.frame.lifecycle);
      setConnection('idle');
      connectSocket(result.session_id, result.frame.frame_seq);
    },
    [connectSocket],
  );

  const execute = useCallback(async (work: () => Promise<void>) => {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    setControlMessage('');
    try {
      await work();
    } catch (err) {
      setControlMessage(err instanceof Error ? err.message : String(err));
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }, []);

  const postRunAction = (action: string, rid: string | null = sessionRef.current, body: unknown = {}) =>
    apiRequest(`/api/${action}`, { run_id: rid }, body);

  const isActiveLifecycle = (lc: string | null) => lc === 'running' || lc === 'paused';

  const handleStart = () =>
    execute(async () => {
      const legacy = formValues.simulator === 'legacy';
      if (legacy && formValues.n_agvs > 12) {
        throw new Error(t.legacyCapError);
      }
      const options: Record<string, unknown> = {
        layout: formValues.layout,
        n_agvs: formValues.n_agvs,
        n_tasks: formValues.n_tasks,
        speed: formValues.speed,
        max_steps: formValues.max_steps,
      };
      if (!legacy) {
        options.shift_hours = formValues.shift_hours;
        const researchFields = ['release_policy', 'shift_days', 'enable_hj_coopt', 'traffic_planner_mode', 'enable_traffic_production_feedback', 'repair_class_mix',
          'work_budget_matched', 'station_priority_mode', 'enable_commitment_preemption', 'layout_variant',
          'enable_online_crc_lns', 'enable_dynamic_recovery', 'enable_core_sched_joint', 'core_sched_variant',
          'reservation_backend'] as const;
        for (const key of researchFields) {
          if (formValues[key] !== undefined) options[key] = formValues[key];
        }
        if (formValues.layout_variant && formValues.layout_variant !== 'L0_frozen') {
          options.authority_level = 'A2_LAYOUT_CODESIGN';
        } else if (formValues.authority_level === 'A1_FIXED_TRAFFIC_ORG' || formValues.fixed_layout_contract
          || formValues.enable_smart_chaining || formValues.enable_fixed_layout_convoy) {
          options.authority_level = formValues.authority_level ?? 'A0_FIXED_STRICT';
        }
        if (options.authority_level !== 'A2_LAYOUT_CODESIGN') {
          for (const key of ['enable_smart_chaining', 'enable_fixed_layout_convoy', 'enable_a1_traffic_org', 'fixed_layout_contract'] as const) {
            options[key] = formValues[key] ?? false;
          }
        }
        const researchDays = formValues.shift_days ?? 1;
        const paced = config?.research_release_policies?.includes(formValues.release_policy ?? 'static');
        if (paced || researchDays > 1) {
          options.max_steps = Math.max(formValues.max_steps, researchDays * 86400);
        }
        options.kitting_mode = formValues.kitting_mode;
        options.algorithms = algSelection;
        if (formValues.model_preset && formValues.model_preset !== 'custom') {
          options.model_preset = formValues.model_preset;
        }
        if (formValues.g4_parallel_bays) options.bay_capacity_mode = 'g4_parallel_bays';
        if (formValues.non_nested_fleet) options.fleet_model = 'non_nested_5class';
        if (formValues.dispatch_chaining) options.dispatch_chaining = true;
        if (formValues.escrow_gated) options.admission_control_mode = 'escrow_gated';
        if (formValues.physical_feedback) options.physical_feedback = true;
        if (formValues.realistic_g4) options.whole_line_timing_mode = 'realistic_g4';
      }
      const prevSid = sessionRef.current;
      const prevSimSid = savedSimulation?.session_id;
      if (prevSid && isActiveLifecycle(lifecycle)) {
        await postRunAction('stop', prevSid);
        setLifecycle('stopped');
      }
      if (prevSimSid && prevSimSid !== prevSid) {
        try {
          await postRunAction('stop', prevSimSid);
        } catch {
          // already finished/stopped
        }
      }
      const result = await apiRequest<SessionRunResult>(legacy ? '/api/run' : '/api/sessions', null, options);
      setSavedSimulation(result);
      setSimulationIsLegacy(legacy);
      showSession(result);
    });

  const handleSwitchSource = (mode: DataSourceMode) =>
    execute(async () => {
      const prevSid = sessionRef.current;
      let latestSim = savedSimulation;
      if (frameRef.current?.data_source === 'SIMULATION_LIVE' && prevSid && map) {
        if (lifecycle === 'running') {
          await postRunAction('pause', prevSid);
        }
        latestSim = {
          session_id: prevSid,
          map,
          frame: {
            ...frameRef.current,
            lifecycle: lifecycle === 'running' ? 'paused' : (lifecycle ?? frameRef.current.lifecycle),
          },
        };
        setSavedSimulation(latestSim);
      }
      const options: Record<string, unknown> = { mode, speed: formValues.speed };
      if (mode === 'OFFLINE_REPLAY' && latestSim) {
        options.replay_run_id = latestSim.session_id;
      } else {
        options.layout = map?.scenario_id || formValues.layout;
      }
      if (prevSid && prevSid !== latestSim?.session_id && isActiveLifecycle(lifecycle)) {
        await postRunAction('stop', prevSid);
        setLifecycle('stopped');
      }
      const result = await apiRequest<SessionRunResult>('/api/run', null, options);
      showSession(result);
    });

  const handleReturnToSim = () =>
    execute(async () => {
      if (isActiveLifecycle(lifecycle)) {
        await postRunAction('stop');
      }
      if (savedSimulation) showSession(savedSimulation);
    });

  const handleCloseCustody = useCallback(() => setCustodyTarget(null), []);

  const selectedScenario = scenarios.find((scenario) => scenario.scenario_id === formValues.layout);
  const selectWorkbenchMap = (mapId: string) => {
    const entry = scenarios.find((scenario) => scenario.scenario_id === mapId);
    setFormValues((prev) => ({ ...prev, layout: mapId, simulator: 'unified', layout_variant: 'L0_frozen',
      model_preset: mapId.startsWith('custom:') ? 'custom' : prev.model_preset,
      enable_core_sched_joint: mapId.startsWith('custom:') ? false : prev.enable_core_sched_joint,
      n_agvs: mapId.startsWith('custom:') ? Math.max(1, Math.min(prev.n_agvs, entry?.authored_parking_slots ?? 1)) : prev.n_agvs,
      physical_feedback: mapId.startsWith('custom:') ? false : prev.physical_feedback,
      authority_level: 'A0_FIXED_STRICT', enable_smart_chaining: false,
      enable_fixed_layout_convoy: false, enable_a1_traffic_org: false, fixed_layout_contract: false,
    }));
    void previewMap(mapId, 'unified', 'L0_frozen');
  };

  const launchDemo = async (demo: Demo) => {
    setDemoBusy(true);
    setShowcaseError('');
    setActiveDemo(demo.id);
    setWorkbench(demo.workbench);
    setCodesign(false);
    try {
      if (demo.id === 'demo_onboarding_ab') {
        if (!scenarios.some((row) => row.scenario_id === demo.scenario_id)) {
          await apiRequest('/api/maps/register', null, { payload: demo.preset.payload, declared_tier: 'FLEET_MAP' });
          await refreshCatalog();
        }
        selectWorkbenchMap(demo.scenario_id);
        setAbPreset({ mapId: demo.scenario_id, start: String(demo.preset.start_node), goal: String(demo.preset.goal_node) });
      } else if (demo.id === 'demo_ie_sizing') {
        setIePreset((previous) => ({ key: (previous?.key ?? 0) + 1, inputs: {
          scenario_id: demo.scenario_id, target_wagons_per_day: Number(demo.preset.target_wagons_per_day),
          target_turnaround_min: Number(demo.preset.target_turnaround_min), shift_hours: Number(demo.preset.shift_hours),
          fleet_candidates: demo.preset.fleet_candidates as number[],
        } }));
      } else {
        const runPreset = demo.id === 'demo_hil_recovery'
          ? { ...(demos.find((entry) => entry.id === 'demo_railway03_core_sched')?.preset ?? {}),
              enable_core_sched_joint: false, enable_dynamic_recovery: true }
          : demo.preset;
        setFormValues((prev) => ({ ...prev, layout: demo.scenario_id, simulator: 'unified', layout_variant: 'L0_frozen',
          authority_level: 'A0_FIXED_STRICT', enable_smart_chaining: false, enable_fixed_layout_convoy: false,
          enable_a1_traffic_org: false, enable_online_crc_lns: false, enable_dynamic_recovery: false, enable_core_sched_joint: false,
          enable_hj_coopt: false, enable_traffic_production_feedback: false, enable_commitment_preemption: false,
          release_policy: 'static', shift_days: 1, repair_class_mix: null, work_budget_matched: false,
          g4_parallel_bays: false, non_nested_fleet: false, dispatch_chaining: false, escrow_gated: false,
          physical_feedback: false, realistic_g4: false, kitting_mode: 'HYBRID_KITTING',
          ...runPreset as Partial<RunFormValues>,
        }));
        setLeftOpen(true);
        void previewMap(demo.scenario_id, 'unified', 'L0_frozen');
      }
    } catch (err) {
      setShowcaseError(err instanceof Error ? err.message : String(err));
    } finally {
      setDemoBusy(false);
    }
  };

  const applyVariant = (variant: LayoutVariant) => {
    setFormValues((prev) => ({ ...prev, layout: 'railway03_slp', simulator: 'unified', layout_variant: variant }));
    setLeftOpen(true);
    setWorkbench('overview');
    void previewMap('railway03_slp', 'unified', variant);
    requestAnimationFrame(() => document.getElementById('layout-variant')?.focus());
  };

  return (
    <div className="h-screen w-screen overflow-hidden flex flex-col bg-[#f4f6fa] text-slate-900">
      {/* Top 54px Mission Control Header */}
      <TopBar
        t={t}
        lang={lang}
        onToggleLang={toggleLang}
        frame={frame}
        authority={(workbench === 'engineering' && codesign) ? 'A2_LAYOUT_CODESIGN'
          : workbench === 'workshop' ? (formValues.authority_level ?? 'A0_FIXED_STRICT')
          : frame?.authority_level ?? (formValues.layout_variant !== 'L0_frozen' ? 'A2_LAYOUT_CODESIGN'
            : (formValues.authority_level ?? 'A0_FIXED_STRICT'))}
        maturity={(workbench === 'engineering' && codesign) ? scenarios.find((s) => s.scenario_id === 'railway03_slp')?.maturity
          : workbench === 'workshop' ? selectedScenario?.maturity
          : frame?.map_maturity ?? scenarios.find((s) => s.scenario_id === map?.scenario_id)?.maturity ?? selectedScenario?.maturity}
        map={map}
        sessionId={sessionId}
        lifecycle={lifecycle}
        connection={connection}
        onReconnect={() => connectSocket()}
        onOpenMapAudit={() => setMapAuditOpen(true)}
        leftOpen={leftOpen}
        rightOpen={rightOpen}
        bottomOpen={bottomOpen}
        onToggleLeft={() => setLeftOpen((v) => !v)}
        onToggleRight={() => setRightOpen((v) => !v)}
        onToggleBottom={() => setBottomOpen((v) => !v)}
      />

      <nav aria-label={t.workbench} className="flex shrink-0 gap-1 overflow-x-auto border-b border-slate-200 bg-white px-3 py-1.5">
        {([['overview', LayoutDashboard], ['workshop', MapPinned], ['engineering', Calculator],
          ['production', Workflow], ['fleet', Truck], ['analytics', Activity]] as const).map(([view, Icon]) =>
          <button key={view} type="button" aria-pressed={workbench === view} data-workbench-nav={view}
            onClick={() => { setWorkbench(view); setActiveDemo(undefined); }} className={`flex shrink-0 items-center gap-1.5 rounded-md px-3 py-1.5 text-[12px] font-semibold ${
              workbench === view ? 'bg-sky-100 text-sky-900' : 'text-slate-600 hover:bg-slate-100'}`}>
            <Icon className="size-3.5" />{consoleCopy.workbenches[view]}
          </button>)}
      </nav>
      <nav aria-label={consoleCopy.showcase} className="flex shrink-0 items-center gap-1.5 overflow-x-auto border-b border-slate-200 bg-slate-50 px-3 py-1.5">
        <span className="shrink-0 pr-1 text-[10px] font-bold text-slate-600">{consoleCopy.showcase}</span>
        {demos.map((demo) => <button key={demo.id} type="button" data-demo={demo.id} disabled={demoBusy || busy}
          aria-pressed={activeDemo === demo.id} onClick={() => void launchDemo(demo)} className={`shrink-0 rounded border px-2 py-1 text-[11px] font-semibold ${
            activeDemo === demo.id ? 'border-sky-400 bg-sky-100 text-sky-950' : 'border-slate-200 bg-white text-slate-700 hover:bg-sky-50'}`}>
          {consoleCopy.demos[demo.id]}
        </button>)}
      </nav>
      {showcaseError && <p role="alert" className="px-4 py-1 text-xs text-rose-700">{consoleCopy.failed} ? {showcaseError}</p>}
      <main data-workbench={workbench} className="flex-1 min-h-0 flex flex-col overflow-hidden">
        {workbench === 'workshop' && <div className="flex-1 overflow-y-auto"><MapOnboardingPanel t={t} lang={lang} scenarios={scenarios}
          mapId={formValues.layout} authority={formValues.authority_level ?? 'A0_FIXED_STRICT'} demo={abPreset}
          fleetSize={formValues.n_agvs} onSelect={selectWorkbenchMap} onRegistryChange={refreshCatalog} /></div>}
        {workbench === 'engineering' && <div className={codesign ? 'flex-1 overflow-y-auto' : 'shrink-0'}>
          <div className="mx-auto flex max-w-[1500px] gap-2 px-4 py-2">
            <button type="button" aria-pressed={!codesign} onClick={() => setCodesign(false)} className="rounded border border-slate-200 bg-white px-2 py-1 text-xs aria-pressed:bg-sky-100">{consoleCopy.title}</button>
            <button type="button" aria-pressed={codesign} onClick={() => setCodesign(true)} className="rounded border border-slate-200 bg-white px-2 py-1 text-xs aria-pressed:bg-violet-100">A2 · {t.codesignStudio}</button>
          </div>
          {codesign && <CodesignStudio t={t} fleetSize={formValues.n_agvs} initialVariant={formValues.layout_variant ?? 'L0_frozen'} onApply={applyVariant} />}
        </div>}
        <div className={workbench === 'engineering' && !codesign ? 'min-h-0 grow overflow-y-auto' : 'hidden'}>
          <IEWorkbenchPanel key={iePreset?.key ?? 0} lang={lang} scenarios={scenarios} demo={iePreset?.inputs} />
        </div>
        {workbench === 'analytics' && <div className="flex-1 overflow-y-auto">
          <HilLoopPanel key={activeDemo} t={t} initialDrill={activeDemo === 'demo_hil_recovery' ? 'comms_timeout' : undefined} />
          {frame && <div className="mx-auto grid max-w-[1440px] gap-3 px-6 pb-6 md:grid-cols-2"><ShiftTaktPanel t={t} frame={frame} /><BottleneckPanel t={t} frame={frame} sessionId={sessionId} /></div>}
        </div>}
        <div className={cockpit ? 'flex flex-1 min-h-0 flex-col overflow-hidden' : 'hidden'}>
        {workbench === 'fleet' && <p className="border-b border-slate-200 bg-white px-4 py-1 text-xs font-semibold text-slate-700" data-fleet-concurrency>
          {consoleCopy.fleetLive} ? {frame?.n_agvs ?? formValues.n_agvs} / {frame?.state?.rf_mars?.active_concurrent_agvs ?? '?'} / {frame?.state?.rf_mars?.peak_concurrent_agvs ?? '?'}
        </p>}
        {/* Upper Arena: Left Rail | Center Hero Digital-Twin Canvas | Right Analytics Rail */}
        <div className="flex-1 min-h-0 flex overflow-hidden">
          {/* Left Rail: Run Controls + L2-L5 Algorithm Stack */}
          {leftOpen && (
            <aside className="w-[312px] shrink-0 h-full overflow-y-auto scada-panel border-y-0 border-l-0 p-3 flex flex-col gap-3">
              <RunControlsPanel
                t={t}
                lang={lang}
                config={config}
                scenarios={scenarios}
                values={formValues}
                onChangeValues={(patch) => setFormValues((prev) => ({ ...prev, ...patch }))}
                onLayoutChange={previewMap}
                busy={busy}
                sessionId={sessionId}
                lifecycle={lifecycle}
                connection={connection}
                frame={frame}
                map={map}
                hasSimulation={Boolean(savedSimulation)}
                simulationIsLegacy={simulationIsLegacy}
                selectedNode={selectedNode}
                controlMessage={controlMessage}
                onStart={handleStart}
                onPause={() => execute(async () => { await postRunAction('pause'); })}
                onResume={() =>
                  execute(async () => {
                    if (!sessionRef.current || !frameRef.current) return;
                    await apiRequest('/api/resume', null, {
                      session_id: sessionRef.current,
                      state_revision: frameRef.current.state_revision,
                    });
                  })
                }
                onStop={() => execute(async () => { await postRunAction('stop'); })}
                onApplySpeed={() =>
                  execute(async () => {
                    await postRunAction('speed', sessionRef.current, { speed: formValues.speed });
                  })
                }
                onReplay={() => handleSwitchSource('OFFLINE_REPLAY')}
                onPhysical={() => handleSwitchSource('PHYSICAL_F3_DEFERRED')}
                onReturnToSim={handleReturnToSim}
                onAttachBridge={(host, port) =>
                  execute(async () => {
                    await apiRequest('/api/live/attach', null, { host, port });
                    setControlMessage(t.bridgeAttachedMsg);
                  })
                }
                onDetachBridge={() =>
                  execute(async () => {
                    await apiRequest('/api/live', null, undefined, 'DELETE');
                    setControlMessage(t.bridgeDetachedMsg);
                  })
                }
                onOrderAtNode={() =>
                  execute(async () => {
                    if (!selectedNode) return;
                    const res = await postRunAction('order', sessionRef.current, {
                      station: selectedNode.id,
                    }) as { task_id?: string };
                    setControlMessage(
                      `Order accepted at ${selectedNode.id}. Task ${res.task_id ?? 'queued'}.`,
                    );
                  })
                }
                onInsertUrgent={(pickup, dropoff, urgent) =>
                  execute(async () => {
                    const endpoints = urgent?.existing_job_id !== undefined || urgent?.wagon_id !== undefined
                      ? {} : { pickup, dropoff };
                    const res = await postRunAction('urgent', sessionRef.current, {
                      ...endpoints, ...urgent,
                    }) as { task_id?: string };
                    setControlMessage(
                      `Urgent transport accepted. Task ${res.task_id ?? 'queued'}.`,
                    );
                  })
                }
                onInjectFault={(kind, target, durationS) =>
                  execute(async () => {
                    const res = await postRunAction('fault', sessionRef.current, {
                      kind,
                      target,
                      duration_s: durationS,
                    }) as { fault?: Record<string, unknown> };
                    const detail = res.fault ?? {};
                    const extra = detail.rejected_serial
                      ? `rejected_serial=${String(detail.rejected_serial)}`
                      : detail.resource ?? detail.bay ?? '';
                    setControlMessage(`Fault ${kind} applied (${String(extra)}).`);
                  })
                }
              />

              <AlgorithmsPanel
                t={t}
                providers={config?.providers ?? []}
                selection={algSelection}
                onSelect={(role, providerId) =>
                  setAlgSelection((prev) => ({ ...prev, [role]: providerId }))
                }
                disabled={formValues.simulator === 'legacy'}
                activeAlgorithms={frame?.algorithms ?? []}
              />
            </aside>
          )}

          {/* Center Hero Digital-Twin Map */}
          <FleetCanvas
            t={t}
            map={map}
            frame={frame}
            selectedNodeId={selectedNode?.id ?? null}
            onInspectNode={(node) => setSelectedNode(node)}
          />

          {/* Right Rail: Shift & Takt KPIs + Read-Only Bottleneck & CAPEX + MES/WMS */}
          {rightOpen && (
            <aside className="w-[348px] shrink-0 h-full overflow-y-auto scada-panel border-y-0 border-r-0 p-3 flex flex-col gap-3">
              <ShiftTaktPanel t={t} frame={frame} />
              <BottleneckPanel t={t} frame={frame} sessionId={sessionId} />
              <MesWmsPanel
                t={t}
                frame={frame}
                busy={busy}
                onExpediteWorkorder={(workorderId, wagonId) =>
                  execute(async () => {
                    if (!sessionRef.current) return;
                    await apiRequest('/api/mes/workorders', { session_id: sessionRef.current }, {
                      workorder_id: workorderId,
                      wagon_id: wagonId ?? null,
                      priority: 'expedited',
                      expedite: true,
                    });
                  })
                }
                onReplenishSku={(sku) =>
                  execute(async () => {
                    if (!sessionRef.current) return;
                    await apiRequest('/api/wms/transactions', { session_id: sessionRef.current }, {
                      tx_type: 'REPLENISH',
                      sku,
                      qty: 10,
                      note: 'operator console replenish',
                    });
                  })
                }
              />
            </aside>
          )}
        </div>

        {/* Lower Full-Width Dock: Production & AGV Transport Gantt */}
        {bottomOpen && (
          <div className="h-[296px] shrink-0 min-h-0">
            <GanttPanel
              t={t}
              sessionId={sessionId}
              frame={frame}
              onInspectBar={(pinned, bar) => setCustodyTarget({ frame: pinned, bar })}
            />
          </div>
        )}
        </div>
      </main>

      {/* Slide-Over Glass Custody & 7-Stage Receipt Drawer */}
      <CustodyDrawer
        t={t}
        sessionId={sessionId}
        target={custodyTarget}
        onClose={handleCloseCustody}
      />

      {/* Slide-Over G1-G6 Map Audit Drawer */}
      <MapAuditDrawer
        t={t}
        open={mapAuditOpen}
        layoutId={map?.scenario_id ?? formValues.layout}
        layoutVariant={map?.layout_variant}
        fleetSize={frame?.n_agvs ?? formValues.n_agvs}
        onClose={() => setMapAuditOpen(false)}
      />
    </div>
  );
}
export default App;
