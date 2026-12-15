import { memo, useCallback, useEffect, useRef, useState } from 'react';
import { Activity, Calculator, LayoutDashboard, MapPinned, Truck, Workflow } from 'lucide-react';
import { TopBar } from './components/TopBar';
import { FleetCanvas } from './components/FleetCanvas';
import {
  RunActionDock,
  RunControlsPanel,
  type RunFormValues,
} from './components/RunControlsPanel';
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
import { buildRunRequestPayload } from './lib/runRequest';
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

// Bounded reconnect policy for transient WebSocket drops.
const SOCKET_RETRY_BASE_MS = 1000;
const SOCKET_RETRY_MAX_DELAY_MS = 15_000;
const SOCKET_MAX_RETRIES = 8;
//: React-visible frame state refreshes at ~5 Hz; the canvas consumes every raw WS
//: keyframe immediately through the imperative live channel below.
const LIVE_UI_FLUSH_MS = 200;

function makeDefaultForm(cfg?: ConsoleConfig | null): RunFormValues {
  return {
    layout: 'railway03_slp',
    layout_variant: 'L0_frozen',
    enable_online_crc_lns: false,
    execution_strategy: 'a0_core_sched',
    enable_core_sched_joint: true,
    core_sched_variant: 'S1_M1_Governor',
    enable_dynamic_recovery: false,
    simulator: 'unified',
    authority_level: 'A0_FIXED_STRICT',
    model_preset: 'M2-Std',
    n_agvs: 19,
    n_tasks: 20,
    shift_hours: 24,
    kitting_mode: cfg?.defaults.kitting_mode ?? 'SERIAL_MATCHED',
    speed: 180,
    max_steps: 86400,
    max_steps_overridden: false,
    seed: 0,
    wip_cap: 6,
    f2_disturbance_profile: 'nominal',
    process_topology_mode: 'flat_4branch',
    wms_inventory_mode: 'legacy_accounting',
    asrs_physical_dispatch: false,
    conflict_lock_mode: 'boundary',
    enable_pdg_liveness: false,
    reservation_backend: 'auto',
    traffic_planner_mode: 'T6_sgm_memir',
    release_policy: 'static',
    shift_days: 1,
    repair_class_mix: null,
    station_priority_mode: 'fifo',
    enable_hj_coopt: false,
    enable_traffic_production_feedback: false,
    work_budget_matched: false,
    enable_commitment_preemption: false,
    enable_r3_runtime: false,
    enable_v400: false,
    g4_parallel_bays: false,
    non_nested_fleet: false,
    dispatch_chaining: false,
    escrow_gated: false,
    physical_feedback: false,
    realistic_g4: false,
    planner: 'static',
    allocator: 'greedy',
    policy: 'preempt_unpicked',
    aisle_capacity: 2,
    urgent_ratio: 0.15,
  };
}

function consoleScenarios(scenarios: ScenarioEntry[]): ScenarioEntry[] {
  return scenarios.map((scenario) => {
    const tier = String(scenario.tier);
    if (tier === 'diagnostic_benchmark') return { ...scenario, tier: 'micro_benchmark' };
    if (tier !== 'core_factory') return scenario;
    const displayTiers: Record<string, ScenarioEntry['tier']> = {
      'Workshop-F': 'historical_workshop',
      wheelset_workshop_v2: 'wheelset_process',
    };
    return { ...scenario, tier: displayTiers[scenario.scenario_id] ?? 'formal_railway' };
  });
}

const MemoShiftTaktPanel = memo(ShiftTaktPanel);
const MemoBottleneckPanel = memo(BottleneckPanel);
const MemoMesWmsPanel = memo(MesWmsPanel);
const MemoGanttPanel = memo(GanttPanel);
const MemoCustodyDrawer = memo(CustodyDrawer);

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
  const cockpit =
    workbench === 'overview' || workbench === 'production' || workbench === 'fleet';

  const [config, setConfig] = useState<ConsoleConfig | null>(null);
  const [scenarios, setScenarios] = useState<ScenarioEntry[]>([]);
  const [formValues, setFormValues] = useState<RunFormValues>(() => makeDefaultForm());
  const [algSelection, setAlgSelection] = useState<Record<string, string>>({});

  // Runtime session state
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [frame, setFrame] = useState<FramePayload | null>(null);
  const [map, setMap] = useState<MapData | null>(null);
  const [lifecycle, setLifecycle] = useState<string | null>(null);
  const [panelSnapshot, setPanelSnapshot] = useState<{
    frame: FramePayload | null;
    lifecycle: string | null;
    sessionId: string | null;
  }>({ frame: null, lifecycle: null, sessionId: null });
  const panelUpdatedAt = useRef(0);
  // Flush immediately on lifecycle/session transitions or snapshot resets, then
  // throttle to ~4.5 Hz while frames stream. Non-running states must NOT force a
  // flush on every render (that defeated the memoized telemetry panels).
  const flushPanels =
    lifecycle !== panelSnapshot.lifecycle ||
    sessionId !== panelSnapshot.sessionId ||
    (!panelSnapshot.frame && Boolean(frame)) ||
    (Boolean(frame?.snapshot_reset) && frame !== panelSnapshot.frame);
  const panelFrame = flushPanels ? frame : panelSnapshot.frame;

  useEffect(() => {
    const flush = () => {
      panelUpdatedAt.current = performance.now();
      setPanelSnapshot({ frame, lifecycle, sessionId });
    };
    const remaining = 220 - (performance.now() - panelUpdatedAt.current);
    if (flushPanels || remaining <= 0) {
      flush();
      return;
    }
    const timer = window.setTimeout(flush, remaining);
    return () => window.clearTimeout(timer);
  }, [frame, lifecycle, sessionId, flushPanels]);
  const [connection, setConnection] = useState<ConnectionState>('idle');
  const [socketAuthError, setSocketAuthError] = useState<{ code: number; reason: string } | null>(null);
  const [reconnectExhausted, setReconnectExhausted] = useState(false);
  const [busy, setBusy] = useState(false);
  const [controlMessage, setControlMessage] = useState('');
  const [selectedNode, setSelectedNode] = useState<MapNode | null>(null);
  const [custodyTarget, setCustodyTarget] = useState<CustodyTarget | null>(null);
  const [mapAuditOpen, setMapAuditOpen] = useState(false);

  // Saved live simulation for return from replay / F3 deferred
  const [savedSimulation, setSavedSimulation] = useState<SessionRunResult | null>(null);
  const [simulationIsLegacy, setSimulationIsLegacy] = useState(false);
  const [sessionScenarioId, setSessionScenarioId] = useState<string | null>(null);

  // Collapsible cockpit rails (adapt smoothly per workbench focus and viewport width)
  const [leftOpen, setLeftOpen] = useState(() =>
    typeof window === 'undefined' ? true : window.innerWidth >= 900,
  );
  const [rightOpen, setRightOpen] = useState(() =>
    typeof window === 'undefined' ? true : window.innerWidth >= 1200,
  );
  const [bottomOpen, setBottomOpen] = useState(() =>
    typeof window === 'undefined' ? true : window.innerWidth >= 900,
  );

  const prevViewportBandRef = useRef<'narrow' | 'medium' | 'wide'>(
    typeof window === 'undefined'
      ? 'wide'
      : window.innerWidth < 900
        ? 'narrow'
        : window.innerWidth < 1200
          ? 'medium'
          : 'wide',
  );

  useEffect(() => {
    const syncViewportRails = () => {
      const w = window.innerWidth;
      const nextBand: 'narrow' | 'medium' | 'wide' =
        w < 900 ? 'narrow' : w < 1200 ? 'medium' : 'wide';
      const prevBand = prevViewportBandRef.current;
      if (nextBand === prevBand) return;
      prevViewportBandRef.current = nextBand;
      if (nextBand === 'narrow') {
        setLeftOpen(false);
        setRightOpen(false);
        setBottomOpen(false);
      } else if (nextBand === 'medium') {
        setLeftOpen(true);
        setRightOpen(false);
        setBottomOpen(true);
      } else {
        setLeftOpen(true);
        setRightOpen(true);
        setBottomOpen(true);
      }
    };
    window.addEventListener('resize', syncViewportRails);
    return () => window.removeEventListener('resize', syncViewportRails);
  }, []);

  // Mutable refs for WebSocket & async race safety
  const socketRef = useRef<WebSocket | null>(null);
  const generationRef = useRef(0);
  const retryRef = useRef<number | null>(null);
  const retryCountRef = useRef(0);
  const heartbeatRef = useRef<number | null>(null);
  const lastMsgRef = useRef(0);
  const sessionRef = useRef<string | null>(null);
  const lifecycleRef = useRef<string | null>(null);
  const frameRef = useRef<FramePayload | null>(null);
  const connRef = useRef<ConnectionState>('idle');
  const previewReqRef = useRef(0);
  const busyRef = useRef(false);

  useEffect(() => {
    sessionRef.current = sessionId;
  }, [sessionId]);

  useEffect(() => {
    lifecycleRef.current = lifecycle;
  }, [lifecycle]);

  useEffect(() => {
    const previous = frameRef.current;
    if (
      !previous ||
      !frame ||
      frame === previous ||
      frame.session_id !== previous.session_id ||
      Boolean(frame.snapshot_reset) ||
      (frame.frame_seq ?? 0) >= (previous.frame_seq ?? 0)
    ) {
      frameRef.current = frame;
    }
  }, [frame]);

  // ---- Real-time live-frame channel -------------------------------------------
  // Every raw WS keyframe is published the instant it lands: subscribers (the
  // canvas) update their motion model synchronously with zero React work. React
  // state only follows at ~5 Hz, so panels/top bar/controls cannot turn incoming
  // frames into a 30 Hz root re-render storm, and lifecycles still flush at once.
  const liveFlushTimerRef = useRef<number | null>(null);
  const liveFlushedAtRef = useRef(0);
  const pendingLiveFrameRef = useRef<FramePayload | null>(null);
  const liveFrameRef = useRef<FramePayload | null>(null);
  const liveSubscribersRef = useRef(new Set<(live: FramePayload) => void>());
  const uiLifecycleRef = useRef<string | null>(null);
  const publishLiveRef = useRef<(live: FramePayload) => void>(() => undefined);

  const flushLiveFrame = useCallback(() => {
    if (liveFlushTimerRef.current !== null) {
      window.clearTimeout(liveFlushTimerRef.current);
      liveFlushTimerRef.current = null;
    }
    const next = pendingLiveFrameRef.current;
    if (!next) return;
    pendingLiveFrameRef.current = null;
    liveFlushedAtRef.current = performance.now();
    uiLifecycleRef.current = next.lifecycle ?? null;
    setFrame(next);
    setLifecycle(next.lifecycle);
  }, []);

  const publishLiveFrame = useCallback(
    (live: FramePayload) => {
      liveFrameRef.current = live;
      liveSubscribersRef.current.forEach((notify) => notify(live));
      pendingLiveFrameRef.current = live;
      const urgent =
        Boolean(live.snapshot_reset) ||
        live.type === 'snapshot' ||
        (live.lifecycle ?? null) !== uiLifecycleRef.current ||
        live.lifecycle !== 'running' ||
        !frameRef.current;
      if (urgent) {
        flushLiveFrame();
        return;
      }
      if (liveFlushTimerRef.current !== null) return;
      const wait = Math.max(0, LIVE_UI_FLUSH_MS - (performance.now() - liveFlushedAtRef.current));
      liveFlushTimerRef.current = window.setTimeout(() => {
        liveFlushTimerRef.current = null;
        flushLiveFrame();
      }, wait);
    },
    [flushLiveFrame],
  );

  const subscribeLiveFrames = useCallback((notify: (live: FramePayload) => void) => {
    liveSubscribersRef.current.add(notify);
    if (liveFrameRef.current) notify(liveFrameRef.current);
    return () => {
      liveSubscribersRef.current.delete(notify);
    };
  }, []);

  useEffect(() => {
    publishLiveRef.current = publishLiveFrame;
  }, [publishLiveFrame]);

  useEffect(
    () => () => {
      if (liveFlushTimerRef.current !== null) window.clearTimeout(liveFlushTimerRef.current);
    },
    [],
  );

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

  const switchWorkbench = useCallback((view: Workbench) => {
    setWorkbench(view);
    setActiveDemo(undefined);
    if (view === 'fleet') {
      setLeftOpen(true);
      setRightOpen(false);
      setBottomOpen(true);
    } else if (view === 'production') {
      setLeftOpen(true);
      setRightOpen(true);
      setBottomOpen(true);
    } else if (view === 'overview') {
      setLeftOpen(true);
      setRightOpen(true);
      setBottomOpen(true);
    }
  }, []);

  // WebSocket connector (strict single active socket + cursor preservation)
  const connectSocket = useCallback(
    (targetSession?: string | null, afterSeq?: number | null) => {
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
        retryCountRef.current = 0;
        setSocketAuthError(null);
        setReconnectExhausted(false);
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
        let msg: FramePayload;
        try {
          msg = JSON.parse(event.data) as FramePayload;
        } catch {
          setControlMessage('Malformed frame from server');
          return;
        }
        if (!msg || typeof msg !== 'object') {
          setControlMessage('Malformed frame from server');
          return;
        }
        lastMsgRef.current = performance.now();
        if (connRef.current !== 'connected') {
          connRef.current = 'connected';
          setConnection('connected');
        }
        if (msg.session_id === sessionRef.current) {
          if (msg.lifecycle === 'error') {
            const rawSummary = (msg as unknown as { summary?: Record<string, unknown> }).summary;
            const errDetail =
              rawSummary && typeof rawSummary === 'object' && 'error' in rawSummary
                ? String(rawSummary.error ?? '')
                : '';
            setControlMessage(errDetail ? `Session error: ${errDetail}` : 'Session entered error state');
          }
          if (msg.type === 'status' && msg.frame_seq === frameRef.current?.frame_seq) {
            if (frameRef.current) {
              frameRef.current = { ...frameRef.current, lifecycle: msg.lifecycle };
            }
            if (liveFrameRef.current?.frame_seq === msg.frame_seq) {
              liveFrameRef.current = { ...liveFrameRef.current, lifecycle: msg.lifecycle };
            }
            if (pendingLiveFrameRef.current?.frame_seq === msg.frame_seq) {
              pendingLiveFrameRef.current = { ...pendingLiveFrameRef.current, lifecycle: msg.lifecycle };
              flushLiveFrame();
            } else {
              uiLifecycleRef.current = msg.lifecycle ?? null;
              setLifecycle(msg.lifecycle);
            }
          } else if (msg.type === 'frame' || msg.type === 'snapshot') {
            if (msg.frame_seq > (frameRef.current?.frame_seq ?? -1) || msg.snapshot_reset) {
              frameRef.current = msg;
              publishLiveRef.current(msg);
            }
          }
        }
      });

      ws.addEventListener('close', (event) => {
        if (attempt !== generationRef.current) return;
        if (heartbeatRef.current !== null) {
          clearInterval(heartbeatRef.current);
          heartbeatRef.current = null;
        }
        connRef.current = 'stale';
        setConnection('stale');
        // 1008 = policy violation (missing/invalid API token) and 4xxx are
        // application-level refusals. Reconnecting cannot succeed, so surface a
        // clear auth/session error instead of starting a 1008 reconnect storm.
        if (event.code === 1008 || (event.code >= 4000 && event.code < 5000)) {
          retryCountRef.current = 0;
          if (retryRef.current !== null) {
            clearTimeout(retryRef.current);
            retryRef.current = null;
          }
          setSocketAuthError({ code: event.code, reason: event.reason ?? '' });
          setReconnectExhausted(false);
          return;
        }
        if (retryCountRef.current >= SOCKET_MAX_RETRIES) {
          setReconnectExhausted(true);
          return;
        }
        const delay = Math.min(
          SOCKET_RETRY_MAX_DELAY_MS,
          SOCKET_RETRY_BASE_MS * 2 ** retryCountRef.current,
        );
        retryCountRef.current += 1;
        if (retryRef.current !== null) clearTimeout(retryRef.current);
        retryRef.current = window.setTimeout(() => {
          retryRef.current = null;
          connectSocket();
        }, delay);
      });
    },
    [],
  );

  const manualReconnect = useCallback(() => {
    retryCountRef.current = 0;
    setReconnectExhausted(false);
    setSocketAuthError(null);
    connectSocket();
  }, [connectSocket]);

  useEffect(() => {
    const onPageHide = () => {
      generationRef.current += 1;
      if (retryRef.current !== null) clearTimeout(retryRef.current);
      if (heartbeatRef.current !== null) clearInterval(heartbeatRef.current);
      socketRef.current?.close();
      connRef.current = 'stale';
      setConnection('stale');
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

  const previewMap = useCallback(
    async (
      layoutId: string,
      simulatorMode: SimulatorMode,
      variant?: LayoutVariant,
      force = false,
    ) => {
      const reqId = ++previewReqRef.current;
      const runningNow = lifecycleRef.current === 'running';
      if (!layoutId || (runningNow && !force)) return;
      if (sessionRef.current && lifecycleRef.current === 'paused' && !force) return;
      try {
        const nextMap = await apiRequest<MapData>('/api/map', {
          layout: layoutId,
          unified: simulatorMode === 'unified',
          layout_variant: variant,
        });
        if (reqId === previewReqRef.current && (force || lifecycleRef.current !== 'running')) {
          setMap(nextMap);
          setSelectedNode(null);
        }
      } catch (err) {
        if (reqId === previewReqRef.current && (force || lifecycleRef.current !== 'running')) {
          setControlMessage(err instanceof Error ? err.message : String(err));
        }
      }
    },
    [],
  );

  const refreshCatalog = useCallback(async () => {
    const catalog = await apiRequest<{ scenarios: ScenarioEntry[] }>('/api/scenarios/catalog');
    setScenarios(consoleScenarios(catalog.scenarios));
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
        setScenarios(consoleScenarios(catalog.scenarios));
        setDemos(showcase.demos);
        setFormValues((prev) => ({
          ...prev,
          layout: 'railway03_slp',
          shift_hours: 24,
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
        await previewMap('railway03_slp', 'unified');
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
      setSessionScenarioId(result.map.scenario_id ?? null);
      setMap(result.map);
      setSelectedNode(null);
      setFrame(result.frame);
      setLifecycle(result.frame.lifecycle);
      setConnection('idle');
      liveFrameRef.current = result.frame;
      pendingLiveFrameRef.current = null;
      uiLifecycleRef.current = result.frame.lifecycle ?? null;
      publishLiveRef.current(result.frame);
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

  const postRunAction = (
    action: string,
    rid: string | null = sessionRef.current,
    body: unknown = {},
  ) => apiRequest(`/api/${action}`, { run_id: rid }, body);

  const isActiveLifecycle = (lc: string | null) => lc === 'running' || lc === 'paused';

  const handleStart = () =>
    execute(async () => {
      const legacy = formValues.simulator === 'legacy';
      if (legacy && formValues.n_agvs > 12) {
        throw new Error(t.legacyCapError);
      }
      // Forward every canonical RunRequest field carried by the form/demo preset
      // (fixed-layout, research, R3, parallel-bay and fleet options) and translate
      // the /api/demos shorthand flags. Legacy keeps its historical knob subset so
      // the backend does not silently promote it to the unified runtime track.
      const options = buildRunRequestPayload(formValues, algSelection);
      const prevSid = sessionRef.current;
      const prevLifecycle = lifecycleRef.current;
      const prevSimSid = savedSimulation?.session_id;
      if (prevSid && isActiveLifecycle(prevLifecycle)) {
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
      const result = await apiRequest<SessionRunResult>(
        legacy ? '/api/run' : '/api/sessions',
        null,
        options,
      );
      setSavedSimulation(result);
      setSimulationIsLegacy(legacy);
      showSession(result);
    });

  const handlePause = () =>
    execute(async () => {
      await postRunAction('pause');
    });

  const handleResume = () =>
    execute(async () => {
      if (!sessionRef.current || !frameRef.current) return;
      await apiRequest('/api/resume', null, {
        session_id: sessionRef.current,
        state_revision: frameRef.current.state_revision,
      });
    });

  const handleQuickSpeed = (nextSpeed: number) => {
    setFormValues((prev) => ({ ...prev, speed: nextSpeed }));
    if (sessionRef.current && isActiveLifecycle(lifecycle)) {
      void execute(async () => {
        await postRunAction('speed', sessionRef.current, { speed: nextSpeed });
      });
    }
  };

  const handleResetDefaults = () => {
    const fresh = makeDefaultForm(config);
    setFormValues(fresh);
    setControlMessage('');
    const terminal =
      lifecycleRef.current === 'error' ||
      lifecycleRef.current === 'finished' ||
      lifecycleRef.current === 'stopped';
    if (terminal) {
      generationRef.current += 1;
      if (retryRef.current !== null) {
        clearTimeout(retryRef.current);
        retryRef.current = null;
      }
      if (heartbeatRef.current !== null) {
        clearInterval(heartbeatRef.current);
        heartbeatRef.current = null;
      }
      socketRef.current?.close();
      socketRef.current = null;
      sessionRef.current = null;
      frameRef.current = null;
      liveFrameRef.current = null;
      pendingLiveFrameRef.current = null;
      uiLifecycleRef.current = null;
      connRef.current = 'idle';
      setConnection('idle');
      setSessionId(null);
      setSessionScenarioId(null);
      setFrame(null);
      setLifecycle(null);
      setPanelSnapshot({ frame: null, lifecycle: null, sessionId: null });
      setSavedSimulation(null);
      setSocketAuthError(null);
      setReconnectExhausted(false);
    }
    void previewMap(fresh.layout, fresh.simulator, fresh.layout_variant);
  };

  const handleSwitchSource = (mode: DataSourceMode) =>
    execute(async () => {
      const prevSid = sessionRef.current;
      const prevLifecycle = lifecycleRef.current;
      const currentFrame = frameRef.current;
      let latestSim = savedSimulation;
      if (currentFrame?.data_source === 'SIMULATION_LIVE' && prevSid && map) {
        if (prevLifecycle === 'running') {
          await postRunAction('pause', prevSid);
        }
        // Snapshot the live session as an immutable object; never mutate the
        // shared frame/lifecycle state in place.
        latestSim = {
          session_id: prevSid,
          map,
          frame: {
            ...currentFrame,
            lifecycle:
              prevLifecycle === 'running' ? 'paused' : (prevLifecycle ?? currentFrame.lifecycle),
          },
        };
        setSavedSimulation(latestSim);
      }
      // Cleanly close the previous session and retire its socket before switching.
      if (prevSid && isActiveLifecycle(prevLifecycle)) {
        await postRunAction('stop', prevSid);
      }
      if (prevSid) {
        generationRef.current += 1;
        if (retryRef.current !== null) {
          clearTimeout(retryRef.current);
          retryRef.current = null;
        }
        if (heartbeatRef.current !== null) {
          clearInterval(heartbeatRef.current);
          heartbeatRef.current = null;
        }
        socketRef.current?.close();
        socketRef.current = null;
        sessionRef.current = null;
        connRef.current = 'idle';
        setConnection('idle');
        setSessionId(null);
        setLifecycle(null);
      }
      const options: Record<string, unknown> = { mode, speed: formValues.speed };
      if (mode === 'OFFLINE_REPLAY' && latestSim) {
        options.replay_run_id = latestSim.session_id;
      } else {
        options.layout = map?.scenario_id || formValues.layout;
      }
      const result = await apiRequest<SessionRunResult>('/api/run', null, options);
      showSession(result);
    });

  const handleReturnToSim = () =>
    execute(async () => {
      if (isActiveLifecycle(lifecycleRef.current)) {
        await postRunAction('stop');
      }
      if (savedSimulation) showSession(savedSimulation);
    });

  const handleCloseCustody = useCallback(() => setCustodyTarget(null), []);
  const handleInspectBar = useCallback<Parameters<typeof GanttPanel>[0]['onInspectBar']>(
    (pinned, bar) => setCustodyTarget({ frame: pinned, bar }), [],
  );
  const handleExpediteWorkorder = useCallback((workorderId: string, wagonId?: string | null) =>
    execute(async () => {
      if (!sessionRef.current) return;
      await apiRequest('/api/mes/workorders', { session_id: sessionRef.current }, {
        workorder_id: workorderId,
        wagon_id: wagonId ?? null,
        priority: 'expedited',
        expedite: true,
      });
    }), [execute]);
  const handleReplenishSku = useCallback((sku: string) =>
    execute(async () => {
      if (!sessionRef.current) return;
      await apiRequest('/api/wms/transactions', { session_id: sessionRef.current }, {
        tx_type: 'REPLENISH', sku, qty: 10, note: 'operator console replenish',
      });
    }), [execute]);

  const selectedScenario = scenarios.find((scenario) => scenario.scenario_id === formValues.layout);
  const selectWorkbenchMap = (mapId: string) => {
    const entry = scenarios.find((scenario) => scenario.scenario_id === mapId);
    setFormValues((prev) => ({
      ...prev,
      layout: mapId,
      simulator: 'unified',
      layout_variant: 'L0_frozen',
      reservation_backend: 'auto',
      model_preset: mapId.startsWith('custom:') ? 'custom' : prev.model_preset,
      enable_core_sched_joint: mapId.startsWith('custom:') ? false : prev.enable_core_sched_joint,
      n_agvs: mapId.startsWith('custom:')
        ? Math.max(1, Math.min(prev.n_agvs, entry?.authored_parking_slots ?? 1))
        : prev.n_agvs,
      physical_feedback: mapId.startsWith('custom:') ? false : prev.physical_feedback,
      authority_level: 'A0_FIXED_STRICT',
      enable_smart_chaining: false,
      enable_fixed_layout_convoy: false,
      enable_a1_traffic_org: false,
      fixed_layout_contract: false,
    }));
    void previewMap(mapId, 'unified', 'L0_frozen');
  };

  const launchDemo = async (demo: Demo) => {
    setDemoBusy(true);
    setShowcaseError('');
    setActiveDemo(demo.id);
    setWorkbench(demo.workbench);
    setCodesign(false);
    if (demo.workbench === 'fleet') {
      setLeftOpen(true);
      setRightOpen(false);
      setBottomOpen(true);
    } else if (demo.workbench === 'production' || demo.workbench === 'overview') {
      setLeftOpen(true);
      setRightOpen(true);
      setBottomOpen(true);
    }
    try {
      if (demo.id === 'demo_onboarding_ab') {
        if (!scenarios.some((row) => row.scenario_id === demo.scenario_id)) {
          await apiRequest('/api/maps/register', null, {
            payload: demo.preset.payload,
            declared_tier: 'FLEET_MAP',
          });
          await refreshCatalog();
        }
        selectWorkbenchMap(demo.scenario_id);
        setAbPreset({
          mapId: demo.scenario_id,
          start: String(demo.preset.start_node),
          goal: String(demo.preset.goal_node),
        });
      } else if (demo.id === 'demo_ie_sizing') {
        setIePreset((previous) => ({
          key: (previous?.key ?? 0) + 1,
          inputs: {
            scenario_id: demo.scenario_id,
            target_wagons_per_day: Number(demo.preset.target_wagons_per_day),
            target_turnaround_min: Number(demo.preset.target_turnaround_min),
            shift_hours: Number(demo.preset.shift_hours),
            fleet_candidates: demo.preset.fleet_candidates as number[],
          },
        }));
      } else {
        const runPreset =
          demo.id === 'demo_hil_recovery'
            ? {
                ...(demos.find((entry) => entry.id === 'demo_railway03_core_sched')?.preset ?? {}),
                execution_strategy: 'a0_core_sched',
    enable_core_sched_joint: true,
                enable_dynamic_recovery: true,
              }
            : demo.preset;
        setFormValues(() => ({
          ...makeDefaultForm(config),
          layout: demo.scenario_id,
          simulator: 'unified',
          layout_variant: 'L0_frozen',
          kitting_mode: 'HYBRID_KITTING',
          ...(runPreset as Partial<RunFormValues>),
          // Presets that do not ask for core-sched must not inherit the default
          // A0 profile: RunRequest's strategy validator would reset fixed-layout flags.
          execution_strategy: runPreset.enable_core_sched_joint ? 'a0_core_sched' : undefined,
        }));
        setLeftOpen(true);
        void previewMap(demo.scenario_id, 'unified', 'L0_frozen', true);
      }
    } catch (err) {
      setShowcaseError(err instanceof Error ? err.message : String(err));
    } finally {
      setDemoBusy(false);
    }
  };

  const applyVariant = (variant: LayoutVariant) => {
    setFormValues((prev) => ({
      ...prev,
      layout: 'railway03_slp',
      simulator: 'unified',
      layout_variant: variant,
      execution_strategy: variant === 'L0_frozen' ? 'standard' : 'a2_codesign',
      enable_core_sched_joint: variant !== 'L0_frozen' ? false : prev.enable_core_sched_joint,
    }));
    setLeftOpen(true);
    setWorkbench('overview');
    void previewMap('railway03_slp', 'unified', variant);
    requestAnimationFrame(() => document.getElementById('execution-strategy')?.focus());
  };

  const ganttHeightClass = !frame
    ? 'h-[116px]'
    : workbench === 'production'
      ? 'h-[352px]'
      : workbench === 'fleet'
        ? 'h-[196px]'
        : 'h-[264px]';

  return (
    <div className="h-screen w-screen overflow-hidden flex flex-col bg-[#f4f6fa] text-slate-900">
      {/* Top 54px Mission Control Header */}
      <TopBar
        t={t}
        lang={lang}
        onToggleLang={toggleLang}
        frame={frame}
        authority={
          workbench === 'engineering' && codesign
            ? 'A2_LAYOUT_CODESIGN'
            : workbench === 'workshop'
              ? (formValues.authority_level ?? 'A0_FIXED_STRICT')
              : (frame?.authority_level ??
                (formValues.layout_variant !== 'L0_frozen'
                  ? 'A2_LAYOUT_CODESIGN'
                  : (formValues.authority_level ?? 'A0_FIXED_STRICT')))
        }
        maturity={
          workbench === 'engineering' && codesign
            ? scenarios.find((s) => s.scenario_id === 'railway03_slp')?.maturity
            : workbench === 'workshop'
              ? selectedScenario?.maturity
              : (frame?.map_maturity ??
                scenarios.find((s) => s.scenario_id === map?.scenario_id)?.maturity ??
                selectedScenario?.maturity)
        }
        map={map}
        sessionId={sessionId}
        lifecycle={lifecycle}
        connection={connection}
        onReconnect={manualReconnect}
        onOpenMapAudit={() => setMapAuditOpen(true)}
        leftOpen={leftOpen}
        rightOpen={rightOpen}
        bottomOpen={bottomOpen}
        onToggleLeft={() => setLeftOpen((v) => !v)}
        onToggleRight={() => setRightOpen((v) => !v)}
        onToggleBottom={() => setBottomOpen((v) => !v)}
      />

      {(socketAuthError || reconnectExhausted) && (
        <div
          role="alert"
          className="shrink-0 flex items-center justify-between gap-3 border-b border-rose-200 bg-rose-50 px-3.5 py-1 text-[11px] text-rose-800"
        >
          <span className="min-w-0 truncate">
            {socketAuthError
              ? `${t.wsAuthError} · WS ${socketAuthError.code}${socketAuthError.reason ? ` · ${socketAuthError.reason}` : ''}`
              : t.wsReconnectExhausted}
          </span>
          <button
            id="ws-reconnect"
            type="button"
            onClick={manualReconnect}
            className="shrink-0 rounded-md border border-rose-300 bg-white px-2 py-0.5 text-[11px] font-semibold text-rose-800 hover:bg-rose-100 cursor-pointer"
          >
            {t.reconnect}
          </button>
        </div>
      )}

      {/* Unified Compact Workbench + One-Click Demos Strip (single row on 1440px+, clean wrap below) */}
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-x-2 gap-y-1 border-b border-slate-200 bg-white px-3 py-1">
        <nav
          aria-label={t.workbench}
          className="flex items-center gap-0.5 overflow-x-auto"
        >
          {(
            [
              ['overview', LayoutDashboard],
              ['workshop', MapPinned],
              ['engineering', Calculator],
              ['production', Workflow],
              ['fleet', Truck],
              ['analytics', Activity],
            ] as const
          ).map(([view, Icon]) => (
            <button
              key={view}
              type="button"
              aria-pressed={workbench === view}
              data-workbench-nav={view}
              onClick={() => switchWorkbench(view)}
              className={`flex shrink-0 items-center gap-1 rounded-md px-2 py-1 text-[11px] font-semibold transition cursor-pointer ${
                workbench === view
                  ? 'bg-sky-100 text-sky-900 shadow-2xs'
                  : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
              }`}
            >
              <Icon className="size-3.5" />
              {consoleCopy.workbenches[view]}
            </button>
          ))}
        </nav>

        {demos.length > 0 && (
          <nav
            aria-label={consoleCopy.showcase}
            className="flex items-center gap-1 overflow-x-auto 2xl:pl-2.5 2xl:border-l 2xl:border-slate-200"
          >
            <span className="shrink-0 pr-0.5 text-[10px] font-bold text-slate-500">
              {consoleCopy.showcase}
            </span>
            {demos.map((demo) => (
              <button
                key={demo.id}
                type="button"
                data-demo={demo.id}
                disabled={demoBusy || busy}
                aria-pressed={activeDemo === demo.id}
                onClick={() => void launchDemo(demo)}
                className={`shrink-0 rounded border px-1.5 py-0.5 text-[10.5px] font-semibold transition cursor-pointer ${
                  activeDemo === demo.id
                    ? 'border-sky-400 bg-sky-100 text-sky-950'
                    : 'border-slate-200 bg-slate-50 text-slate-700 hover:bg-sky-50 hover:border-sky-300'
                }`}
              >
                {consoleCopy.demos[demo.id]}
              </button>
            ))}
          </nav>
        )}
      </div>

      {showcaseError && (
        <p role="alert" className="px-4 py-1 text-xs text-rose-700 bg-rose-50 border-b border-rose-200">
          {consoleCopy.failed} · {showcaseError}
        </p>
      )}

      <main data-workbench={workbench} className="flex-1 min-h-0 flex flex-col overflow-hidden">
        {workbench === 'workshop' && (
          <div className="flex-1 overflow-y-auto">
            <MapOnboardingPanel
              t={t}
              lang={lang}
              scenarios={scenarios}
              mapId={formValues.layout}
              authority={formValues.authority_level ?? 'A0_FIXED_STRICT'}
              demo={abPreset}
              fleetSize={formValues.n_agvs}
              onSelect={selectWorkbenchMap}
              onRegistryChange={refreshCatalog}
            />
          </div>
        )}

        {workbench === 'engineering' && (
          <div className={codesign ? 'flex-1 overflow-y-auto' : 'shrink-0'}>
            <div className="mx-auto flex max-w-[1500px] gap-2 px-4 py-2">
              <button
                type="button"
                aria-pressed={!codesign}
                onClick={() => setCodesign(false)}
                className="rounded border border-slate-200 bg-white px-2.5 py-1 text-xs font-semibold cursor-pointer aria-pressed:bg-sky-100 aria-pressed:border-sky-300"
              >
                {consoleCopy.title}
              </button>
              <button
                type="button"
                aria-pressed={codesign}
                onClick={() => setCodesign(true)}
                className="rounded border border-slate-200 bg-white px-2.5 py-1 text-xs font-semibold cursor-pointer aria-pressed:bg-violet-100 aria-pressed:border-violet-300"
              >
                A2 · {t.codesignStudio}
              </button>
            </div>
            {codesign && (
              <CodesignStudio
                t={t}
                fleetSize={formValues.n_agvs}
                initialVariant={formValues.layout_variant ?? 'L0_frozen'}
                onApply={applyVariant}
              />
            )}
          </div>
        )}

        <div className={workbench === 'engineering' && !codesign ? 'min-h-0 grow overflow-y-auto' : 'hidden'}>
          <IEWorkbenchPanel
            key={iePreset?.key ?? 0}
            lang={lang}
            scenarios={scenarios}
            demo={iePreset?.inputs}
          />
        </div>

        {workbench === 'analytics' && (
          <div className="flex-1 overflow-y-auto">
            <HilLoopPanel
              key={activeDemo}
              t={t}
              initialDrill={activeDemo === 'demo_hil_recovery' ? 'comms_timeout' : undefined}
            />
            {frame && (
              <div className="mx-auto grid max-w-[1440px] gap-3 px-6 pb-6 md:grid-cols-2">
                <MemoShiftTaktPanel t={t} frame={panelFrame} />
                <MemoBottleneckPanel t={t} frame={panelFrame} sessionId={sessionId} />
              </div>
            )}
          </div>
        )}

        <div className={cockpit ? 'flex flex-1 min-h-0 flex-col overflow-hidden' : 'hidden'}>
          {workbench === 'fleet' && (() => {
            const frameMatchesFleet =
              Boolean(frame) &&
              sessionScenarioId === formValues.layout &&
              frame?.n_agvs === formValues.n_agvs;
            return (
              <p
                className="border-b border-slate-200 bg-white px-4 py-1 text-[11px] font-mono-num font-semibold text-slate-700 flex items-center gap-2"
                data-fleet-concurrency
              >
                <span className="w-2 h-2 rounded-full bg-sky-500" />
                {consoleCopy.fleetLive} ·{' '}
                {frameMatchesFleet ? frame!.n_agvs : formValues.n_agvs} /{' '}
                {frameMatchesFleet ? (frame?.state?.rf_mars?.active_concurrent_agvs ?? '—') : '—'} /{' '}
                {frameMatchesFleet ? (frame?.state?.rf_mars?.peak_concurrent_agvs ?? '—') : '—'}
              </p>
            );
          })()}

          {/* Upper Arena: Left Rail (Scrollable Config + Sticky Action Dock) | Center 60fps Canvas | Right Telemetry Rail */}
          <div className="relative flex-1 min-h-0 flex overflow-hidden">
            {leftOpen && (
              <aside className="w-[308px] xl:w-[332px] max-w-[85vw] shrink-0 h-full scada-panel border-y-0 border-l-0 bg-slate-50/95 flex flex-col overflow-hidden max-lg:absolute max-lg:inset-y-0 max-lg:left-0 max-lg:z-30 max-lg:shadow-xl">
                <div className="flex-1 min-h-0 overflow-y-auto p-2.5 flex flex-col gap-2.5">
                  <RunControlsPanel
                    t={t}
                    lang={lang}
                    config={config}
                    scenarios={scenarios}
                    values={formValues}
                    onChangeValues={(patch) => setFormValues((prev) => ({ ...prev, ...patch }))}
                    onLayoutChange={previewMap}
                    onResetDefaults={handleResetDefaults}
                    busy={busy}
                    sessionId={sessionId}
                    lifecycle={lifecycle}
                    frame={frame}
                    map={map}
                    hasSimulation={Boolean(savedSimulation)}
                    simulationIsLegacy={simulationIsLegacy}
                    selectedNode={selectedNode}
                    onStart={handleStart}
                    onQuickSpeed={handleQuickSpeed}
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
                        const res = (await postRunAction('order', sessionRef.current, {
                          station: selectedNode.id,
                        })) as { task_id?: string };
                        setControlMessage(
                          `Order accepted at ${selectedNode.id}. Task ${res.task_id ?? 'queued'}.`,
                        );
                      })
                    }
                    onInsertUrgent={(pickup, dropoff, urgent) =>
                      execute(async () => {
                        const endpoints =
                          urgent?.existing_job_id !== undefined || urgent?.wagon_id !== undefined
                            ? {}
                            : { pickup, dropoff };
                        const res = (await postRunAction('urgent', sessionRef.current, {
                          ...endpoints,
                          ...urgent,
                        })) as { task_id?: string };
                        setControlMessage(
                          `Urgent transport accepted. Task ${res.task_id ?? 'queued'}.`,
                        );
                      })
                    }
                    onInjectFault={(kind, target, durationS) =>
                      execute(async () => {
                        const res = (await postRunAction('fault', sessionRef.current, {
                          kind,
                          target,
                          duration_s: durationS,
                        })) as { fault?: Record<string, unknown> };
                        const detail = res.fault ?? {};
                        const extra = detail.rejected_serial
                          ? `rejected_serial=${String(detail.rejected_serial)}`
                          : (detail.resource ?? detail.bay ?? '');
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
                </div>

                {/* Sticky Bottom Primary Command Dock (Start/Pause/Resume/Stop ALWAYS visible!) */}
                <RunActionDock
                  t={t}
                  config={config}
                  scenarios={scenarios}
                  values={formValues}
                  busy={busy}
                  lifecycle={lifecycle}
                  connection={connection}
                  controlMessage={controlMessage}
                  onStep={() => execute(async () => { await postRunAction('step'); })}
                  onReset={handleStart}
                  onPause={handlePause}
                  onResume={handleResume}
                  onStop={() =>
                    execute(async () => {
                      await postRunAction('stop');
                    })
                  }
                  onApplySpeed={() =>
                    execute(async () => {
                      await postRunAction('speed', sessionRef.current, {
                        speed: formValues.speed,
                      });
                    })
                  }
                />
              </aside>
            )}

            {/* Center Hero 60fps Digital-Twin Map */}
            <FleetCanvas
              t={t}
              lang={lang}
              map={map}
              frame={
                frame && (!sessionScenarioId || map?.scenario_id === sessionScenarioId)
                  ? frame
                  : null
              }
              lifecycle={
                !sessionScenarioId || map?.scenario_id === sessionScenarioId ? lifecycle : null
              }
              connection={connection}
              busy={busy}
              speed={formValues.speed}
              selectedNodeId={selectedNode?.id ?? null}
              onInspectNode={(node) => setSelectedNode(node)}
              onPause={handlePause}
              onResume={handleResume}
              onQuickSpeed={handleQuickSpeed}
              onLiveFrame={subscribeLiveFrames}
            />

            {/* Right Rail: Shift & Takt KPIs + Read-Only Bottleneck & CAPEX + MES/WMS */}
            {rightOpen && (
              <aside className="w-[316px] xl:w-[344px] max-w-[85vw] shrink-0 h-full overflow-y-auto scada-panel border-y-0 border-r-0 bg-white/95 p-3 flex flex-col gap-3 max-lg:absolute max-lg:inset-y-0 max-lg:right-0 max-lg:z-30 max-lg:shadow-xl">
                <MemoShiftTaktPanel t={t} frame={panelFrame} />
                <MemoBottleneckPanel t={t} frame={panelFrame} sessionId={sessionId} />
                <MemoMesWmsPanel
                  t={t}
                  frame={panelFrame}
                  busy={busy}
                  onExpediteWorkorder={handleExpediteWorkorder}
                  onReplenishSku={handleReplenishSku}
                />
              </aside>
            )}
          </div>

          {/* Lower Full-Width Dock: Production & AGV Transport Gantt (height adapts to workbench).
              Deliberately no CSS height transition: every intermediate height resizes the map
              canvas and invalidates its static layer cache, which is pure jank during live runs. */}
          {bottomOpen && (
            <div className={`${ganttHeightClass} shrink-0 min-h-0`}>
              <MemoGanttPanel
                t={t}
                sessionId={sessionId}
                frame={panelFrame}
                onInspectBar={handleInspectBar}
              />
            </div>
          )}
        </div>
      </main>

      {/* Slide-Over Glass Custody & 7-Stage Receipt Drawer */}
      <MemoCustodyDrawer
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
