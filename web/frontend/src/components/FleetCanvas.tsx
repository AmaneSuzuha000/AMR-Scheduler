import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  Crosshair,
  Flame,
  Layers,
  LocateFixed,
  Maximize2,
  Minus,
  Pause,
  Play,
  Plus,
  Route,
  Search,
  Waves,
  X,
  ZoomIn,
} from 'lucide-react';
import type { Dictionary } from '../lib/i18n';
import {
  buildFrameMotionModel,
  buildMapGeomIndex,
  evaluateSceneAtTime,
  formatAreaWatermark,
  mergeFrameMotionModel,
  type EvaluatedScene,
  type EvaluatedVehicle,
  type FrameMotionModel,
} from '../lib/fleetMotion';
import type {
  ConnectionState,
  FramePayload,
  Lang,
  MapData,
  MapNode,
  StationState,
  XY,
} from '../lib/types';

interface CanvasPerf {
  paintMs: { avg: number; p95: number };
  staticCacheHits: number;
  staticCacheMisses: number;
  fps: number;
}

declare global {
  interface Window {
    __AMR_CANVAS_PERF__?: CanvasPerf;
  }
}

interface FleetCanvasProps {
  t: Dictionary;
  lang: Lang;
  map: MapData | null;
  frame: FramePayload | null;
  lifecycle: string | null;
  connection: ConnectionState;
  busy: boolean;
  speed: number;
  selectedNodeId: string | null;
  onInspectNode: (node: MapNode) => void;
  onPause?: () => void;
  onResume?: () => void;
  onQuickSpeed?: (speed: number) => void;
  /**
   * Imperative live-frame channel. Every raw WS keyframe is delivered here the
   * instant it lands, with zero React work, so the canvas can animate at the full
   * display refresh rate while the throttled `frame` prop drives the panels.
   */
  onLiveFrame?: (notify: (live: FramePayload) => void) => () => void;
}

interface PlacedNode {
  node: MapNode;
  important: boolean;
  x: number;
  y: number;
  inside: boolean;
  labelLeft: number;
  labelTop: number;
  labelVisible: boolean;
}

interface ViewTransform {
  scale: number;
  cx: number;
  cy: number;
  x0: number;
  y0: number;
  worldWidth: number;
  worldHeight: number;
  centerX: number;
  centerY: number;
}

interface ScreenVehicleHit {
  vehicle: EvaluatedVehicle;
  sx: number;
  sy: number;
  radius: number;
}

//: React-visible live counters refresh at ~5 Hz; the canvas itself is driven by the
//: imperative live channel at full VSync rate with zero React work per keyframe.
const LIVE_HUD_FLUSH_MS = 200;

const COMPONENT_COLORS: Record<string, { fill: string; stroke: string; trail: string }> = {
  bogie: { fill: '#7c3aed', stroke: '#a78bfa', trail: 'rgba(124, 58, 237, 0.42)' },
  wheelset: { fill: '#0d9488', stroke: '#2dd4bf', trail: 'rgba(13, 148, 136, 0.42)' },
  coupler: { fill: '#0284c7', stroke: '#38bdf8', trail: 'rgba(2, 132, 199, 0.42)' },
  brake_valve: { fill: '#d97706', stroke: '#fbbf24', trail: 'rgba(217, 119, 6, 0.42)' },
};

interface StageAccent {
  fill: string;
  ring: string;
  tint: string;
}

// One distinct accent per production stage so concurrent zones never share a color.
const STAGE_ACCENTS: Record<string, StageAccent> = {
  buffer: { fill: '#475569', ring: '#64748b', tint: 'rgba(100, 116, 139, 0.14)' },
  disassembly: { fill: '#0284c7', ring: '#0ea5e9', tint: 'rgba(14, 165, 233, 0.16)' },
  bogie: { fill: '#7c3aed', ring: '#8b5cf6', tint: 'rgba(124, 58, 237, 0.16)' },
  wheelset: { fill: '#0d9488', ring: '#14b8a6', tint: 'rgba(13, 148, 136, 0.16)' },
  coupler: { fill: '#2563eb', ring: '#3b82f6', tint: 'rgba(37, 99, 235, 0.16)' },
  brake_valve: { fill: '#d97706', ring: '#f59e0b', tint: 'rgba(245, 158, 11, 0.18)' },
  assembly: { fill: '#059669', ring: '#10b981', tint: 'rgba(16, 185, 129, 0.18)' },
  asrs: { fill: '#4f46e5', ring: '#6366f1', tint: 'rgba(99, 102, 241, 0.16)' },
  metrology: { fill: '#be123c', ring: '#fb7185', tint: 'rgba(244, 63, 94, 0.16)' },
};

/**
 * Resolve a stage name OR a dock id fragment to its zone accent. Stage tokens win
 * (they are authoritative during a run); dock-id aliases keep every production
 * zone on its own distinct color while the bay is idle.
 */
function accentForToken(raw: string | undefined | null): StageAccent | null {
  const token = (raw ?? '').toUpperCase();
  if (!token) return null;
  if (token.includes('METROLOGY')) return STAGE_ACCENTS.metrology;
  if (token.includes('CACHE') || token.includes('REINSPECTION')) return STAGE_ACCENTS.asrs;
  if (token.includes('DISASSEMBLY') || token.includes('TEARDOWN') || token.includes('BODY')) {
    return STAGE_ACCENTS.disassembly;
  }
  if (token.includes('BOGIE') || token.includes('INSPECTION')) return STAGE_ACCENTS.bogie;
  if (token.includes('WHEELSET') || token.includes('PREP')) return STAGE_ACCENTS.wheelset;
  if (token.includes('COUPLER') || token.includes('PRESS')) return STAGE_ACCENTS.coupler;
  if (token.includes('BRAKE') || token.includes('FINISHING')) return STAGE_ACCENTS.brake_valve;
  if (token.includes('ASSEMBLY') || token.includes('CLOSING')) return STAGE_ACCENTS.assembly;
  if (
    token.includes('STORAGE') ||
    token.includes('STORE') ||
    token.includes('BEARING') ||
    token.includes('ASRS')
  ) {
    return STAGE_ACCENTS.asrs;
  }
  if (token.includes('STAGING') || token.includes('PARK') || token.includes('BUFFER')) {
    return STAGE_ACCENTS.buffer;
  }
  return null;
}

function stageAccent(nodeId: string, kind: string, stage?: string): StageAccent {
  const byStage = accentForToken(stage);
  if (byStage) return byStage;
  if (kind === 'BUFFER') return STAGE_ACCENTS.buffer;
  const byId = accentForToken(nodeId);
  if (byId) return byId;
  return { fill: '#0284c7', ring: '#38bdf8', tint: 'rgba(2, 132, 199, 0.15)' };
}

function hexToRgba(hex: string, alpha: number): string {
  const raw = hex.replace('#', '');
  const full = raw.length === 3 ? raw.split('').map((c) => c + c).join('') : raw;
  if (full.length !== 6) return hex;
  const int = Number.parseInt(full, 16);
  if (!Number.isFinite(int)) return hex;
  return `rgba(${(int >> 16) & 255}, ${(int >> 8) & 255}, ${int & 255}, ${alpha})`;
}

function drawDockPill(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  text: string,
  fill: string,
) {
  ctx.save();
  ctx.font = '700 8px "JetBrains Mono", Consolas, monospace';
  const tw = ctx.measureText(text).width + 6;
  const bx = x + 14.5;
  const by = y - 5.5;
  drawRoundedRect(ctx, bx, by, tw, 11, 3);
  ctx.fillStyle = fill;
  ctx.fill();
  ctx.strokeStyle = 'rgba(255, 255, 255, 0.92)';
  ctx.lineWidth = 1;
  ctx.stroke();
  ctx.fillStyle = '#ffffff';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(text, bx + tw / 2, by + 5.8);
  ctx.restore();
}

/**
 * Pair every IN dock with the OUT dock that continues its production flowline.
 * Explicit layout pairs are resolved first (teardown/inspection/finishing share the
 * numeric suffix), then prep/press/closing chains, then the generic `*_IN -> *_OUT`.
 */
function buildFlowlinePairs(map: MapData | null): Array<{ inId: string; outId: string }> {
  const nodes = map?.nodes ?? [];
  if (nodes.length === 0) return [];
  const byId = new Set<string>();
  const byLower = new Map<string, string>();
  for (const node of nodes) {
    byId.add(node.id);
    const lower = node.id.toLowerCase();
    if (!byLower.has(lower)) byLower.set(lower, node.id);
  }
  const resolve = (id: string): string | null =>
    byId.has(id) ? id : (byLower.get(id.toLowerCase()) ?? null);
  const seen = new Set<string>();
  const pairs: Array<{ inId: string; outId: string }> = [];
  const push = (inId: string, outCandidate: string) => {
    if (seen.has(inId)) return;
    const outId = resolve(outCandidate);
    if (!outId || outId === inId) return;
    seen.add(inId);
    pairs.push({ inId, outId });
  };
  for (const node of nodes) {
    const id = node.id;
    if (!/(?:^|_)IN(?:_|$)/i.test(id)) continue;
    const suffixPair = /^(D_(?:TEARDOWN|INSPECTION|FINISHING))_IN(?:_(.+))?$/i.exec(id);
    if (suffixPair && suffixPair[2]) {
      push(id, `${suffixPair[1]}_${suffixPair[2]}`);
      continue;
    }
    const chainPair = /^(D_(?:PREP|PRESS|CLOSING))_IN(?:_(.+))?$/i.exec(id);
    if (chainPair) {
      push(id, chainPair[2] ? `${chainPair[1]}_OUT_${chainPair[2]}` : `${chainPair[1]}_OUT`);
      continue;
    }
    const genericOut = id.replace(/(^|_)IN(?=_|$)/i, '$1OUT');
    if (genericOut !== id) push(id, genericOut);
  }
  return pairs;
}

function vehicleDimensions(vehicleClass: string, zoom: number): { w: number; h: number } {
  const zBoost = Math.min(1.42, 0.92 + Math.sqrt(Math.max(0.6, zoom)) * 0.18);
  const cls = vehicleClass.toLowerCase();
  if (cls.includes('heavy')) return { w: 14.5 * zBoost, h: 8.6 * zBoost };
  if (cls.includes('light')) return { w: 10.8 * zBoost, h: 6.8 * zBoost };
  return { w: 12.6 * zBoost, h: 7.6 * zBoost };
}

function createDiagonalHatch(
  ctx: CanvasRenderingContext2D,
  color: string,
  bg: string,
  spacing = 8,
): CanvasPattern | null {
  const tile = document.createElement('canvas');
  tile.width = spacing;
  tile.height = spacing;
  const g = tile.getContext('2d');
  if (!g) return null;
  g.fillStyle = bg;
  g.fillRect(0, 0, spacing, spacing);
  g.strokeStyle = color;
  g.lineWidth = 1;
  g.beginPath();
  g.moveTo(0, spacing);
  g.lineTo(spacing, 0);
  g.moveTo(-spacing / 2, spacing / 2);
  g.lineTo(spacing / 2, -spacing / 2);
  g.moveTo(spacing / 2, spacing * 1.5);
  g.lineTo(spacing * 1.5, spacing / 2);
  g.stroke();
  return ctx.createPattern(tile, 'repeat');
}

function heatColor(intensity: number, alpha: number): string {
  const k0 = Math.max(0, Math.min(1, intensity));
  let r: number;
  let g: number;
  let b: number;
  if (k0 <= 0.5) {
    const k = k0 * 2;
    r = Math.round(245 + (249 - 245) * k);
    g = Math.round(158 + (115 - 158) * k);
    b = Math.round(11 + (22 - 11) * k);
  } else {
    const k = (k0 - 0.5) * 2;
    r = Math.round(249 + (225 - 249) * k);
    g = Math.round(115 + (29 - 115) * k);
    b = Math.round(22 + (72 - 22) * k);
  }
  return `rgba(${r}, ${g}, ${b}, ${alpha.toFixed(3)})`;
}

function drawRoundedRect(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
  r: number,
) {
  const rad = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + rad, y);
  ctx.lineTo(x + w - rad, y);
  ctx.quadraticCurveTo(x + w, y, x + w, y + rad);
  ctx.lineTo(x + w, y + h - rad);
  ctx.quadraticCurveTo(x + w, y + h, x + w - rad, y + h);
  ctx.lineTo(x + rad, y + h);
  ctx.quadraticCurveTo(x, y + h, x, y + h - rad);
  ctx.lineTo(x, y + rad);
  ctx.quadraticCurveTo(x, y, x + rad, y);
  ctx.closePath();
}

function polygonCentroid(pts: XY[]): XY {
  let sx = 0;
  let sy = 0;
  for (const [x, y] of pts) {
    sx += x;
    sy += y;
  }
  return [sx / Math.max(1, pts.length), sy / Math.max(1, pts.length)];
}

export function FleetCanvas({
  t,
  lang,
  map,
  frame,
  lifecycle,
  connection,
  busy,
  speed,
  selectedNodeId,
  onInspectNode,
  onPause,
  onResume,
  onLiveFrame,
}: FleetCanvasProps) {
  const mapViewRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const labelDimsRef = useRef<Map<string, { w: number; h: number }>>(new Map());
  const viewRef = useRef<ViewTransform | null>(null);
  const screenVehiclesRef = useRef<ScreenVehicleHit[]>([]);
  const hatchCacheRef = useRef<{
    ctx: CanvasRenderingContext2D | null;
    obstacle: CanvasPattern | null;
    exclusion: CanvasPattern | null;
  }>({ ctx: null, obstacle: null, exclusion: null });

  const dragRef = useRef<{
    x: number;
    y: number;
    cx: number;
    cy: number;
    scale: number;
    moved: boolean;
  } | null>(null);

  // Smooth phase-locked display clock (mutable refs -> zero React re-renders per keyframe).
  // Advances displayT monotonically at a rock-steady velocity behind anchorSim (~1 keyframe
  // jitter buffer) with zero ease-out pulsation and zero hard-snap teleports between frames.
  const clockRef = useRef<{
    sessionId: string | null;
    prevSim: number;
    anchorSim: number;
    anchorWall: number;
    displayT: number;
    spanEstimate: number;
    rate: number;
    lastFrameWall: number;
    lastFrameSim: number;
    lastPaintWall: number;
  }>({
    sessionId: null,
    prevSim: 0,
    anchorSim: 0,
    anchorWall: 0,
    displayT: 0,
    spanEstimate: 0.045,
    rate: 0,
    lastFrameWall: 0,
    lastFrameSim: 0,
    lastPaintWall: 0,
  });
  const extraLaneAnchorsRef = useRef<Map<string, number>>(new Map());
  const lastDatasetRef = useRef<{
    vehicles: string;
    moving: string;
    carrying: string;
    activeBays: string;
    heatmapMaxWait: string;
  }>({ vehicles: '', moving: '', carrying: '', activeBays: '', heatmapMaxWait: '' });

  const legacyTweenRef = useRef<{
    prevXy: Map<string, XY>;
    frameAt: number;
    sessionId: string | null;
  }>({ prevXy: new Map(), frameAt: 0, sessionId: null });

  const lastFollowSyncRef = useRef(0);
  const staticLayerRef = useRef<{
    canvas: HTMLCanvasElement;
    context: CanvasRenderingContext2D;
    map: MapData | null;
    key: string;
  } | null>(null);
  const perfRef = useRef({
    samples: [] as number[],
    frameTimes: [] as number[],
    frames: 0,
    stats: {
      paintMs: { avg: 0, p95: 0 },
      staticCacheHits: 0,
      staticCacheMisses: 0,
      fps: 0,
    } as CanvasPerf,
  });

  const [zoom, setZoom] = useState(1);
  const [center, setCenter] = useState<[number, number] | null>(null);
  const [viewportSize, setViewportSize] = useState({ width: 0, height: 0 });
  const [placed, setPlaced] = useState<PlacedNode[]>([]);
  const [showHeatmap, setShowHeatmap] = useState(false);
  const [showRoutes, setShowRoutes] = useState(true);
  //: Motion wake trails are opt-in: the translucent smeared wake reads as ghosting
  //: on a live 100-AGV map, so the canvas never paints it unless asked.
  const [showTrails, setShowTrails] = useState(false);
  const [showZones, setShowZones] = useState(true);
  const [hoveringAgv, setHoveringAgv] = useState(false);
  const [selectedAgvId, setSelectedAgvId] = useState<string | null>(null);
  const [followAgv, setFollowAgv] = useState(false);

  // Live summary counters throttled cleanly on incoming frames
  const [liveHud, setLiveHud] = useState<{
    moving: number;
    carrying: number;
    activeBays: number;
    activeWagonCount: number;
    nextDispatchS: number | null;
    selectedVehicle: EvaluatedVehicle | null;
  }>({
    moving: 0,
    carrying: 0,
    activeBays: 0,
    activeWagonCount: 0,
    nextDispatchS: null,
    selectedVehicle: null,
  });

  useEffect(() => {
    setZoom(1);
    setCenter(null);
    setSelectedAgvId(null);
    setFollowAgv(false);
    labelDimsRef.current.clear();
  }, [map]);

  useEffect(() => {
    const el = mapViewRef.current;
    if (!el) return;
    const measure = () => {
      setViewportSize({ width: el.clientWidth, height: el.clientHeight });
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const mapIndex = useMemo(() => buildMapGeomIndex(map), [map]);
  const nodeMap = mapIndex.nodesById;

  // Paired IN -> OUT flowline docks, precomputed once per map: an operating IN dock
  // paints a live flow ribbon across to the OUT dock that continues its line.
  const flowlinePairs = useMemo(() => buildFlowlinePairs(map), [map]);
  const flowlinePairsRef = useRef<Array<{ inId: string; outId: string }>>(flowlinePairs);
  flowlinePairsRef.current = flowlinePairs;

  const stations = useMemo(() => {
    return new Map<string, StationState>((frame?.stations ?? []).map((st) => [st.id, st]));
  }, [frame]);

  const flaggedNodes = useMemo(() => {
    return new Set(
      (frame?.state?.rf_mars?.queue_slack ?? [])
        .filter((e) => e.slack_s < 0 && e.bay_id)
        .map((e) => e.bay_id as string),
    );
  }, [frame]);

  // Compact primitive key so DOM label layout ONLY recomputes when queued/flagged
  // node membership actually changes (prevents 240+ forced layout reflows/sec!).
  const labelPriorityKey = useMemo(() => {
    const queuedIds: string[] = [];
    stations.forEach((st, id) => {
      if (st.queue.length > 0) queuedIds.push(id);
    });
    queuedIds.sort();
    const flaggedIds = Array.from(flaggedNodes).sort();
    return `${queuedIds.join(',')}|${flaggedIds.join(',')}`;
  }, [stations, flaggedNodes]);

  const stationsForLabelsRef = useRef(stations);
  stationsForLabelsRef.current = stations;
  const flaggedForLabelsRef = useRef(flaggedNodes);
  flaggedForLabelsRef.current = flaggedNodes;

  // Everything the painter draws for one keyframe lives in these mutable refs, so a
  // live frame never has to wait for a React commit (and never causes one).
  const paintStateRef = useRef<{
    frame: FramePayload | null;
    motionModel: FrameMotionModel | null;
    stations: Map<string, StationState>;
    flaggedNodes: Set<string>;
    activeBays: number;
    moving: number;
    carrying: number;
    nextDispatchS: number | null;
    selectedVehicle: EvaluatedVehicle | null;
  }>({
    frame: null,
    motionModel: null,
    stations: new Map(),
    flaggedNodes: new Set(),
    activeBays: 0,
    moving: 0,
    carrying: 0,
    nextDispatchS: null,
    selectedVehicle: null,
  });
  const activeBaysRef = useRef(0);
  const lastSceneRef = useRef<EvaluatedScene | null>(null);
  const stationStageByIdRef = useRef<Map<string, string>>(new Map());
  const mapIndexRef = useRef(mapIndex);
  mapIndexRef.current = mapIndex;
  const hudPushedAtRef = useRef(0);

  const queuedStationCount = useMemo(() => {
    let n = 0;
    stations.forEach((st) => {
      if (st.queue.length > 0) n += 1;
    });
    return n;
  }, [stations]);

  // Bay-id -> production stage (stable per layout): idle docks on every zone keep
  // their own distinct accent instead of collapsing to the generic default.
  useEffect(() => {
    const next = new Map<string, string>();
    for (const st of frame?.stations ?? []) {
      if (st.stage) next.set(st.id, st.stage);
    }
    if (next.size > 0) stationStageByIdRef.current = next;
  }, [frame?.stations]);

  const selectedNode = selectedNodeId ? nodeMap.get(selectedNodeId) ?? null : null;

  const worldMetrics = useMemo(() => {
    if (!map?.nodes.length) {
      return { x0: 0, y0: 0, worldWidth: 1, worldHeight: 1 };
    }
    const x0 = map.bounds_m ? 0 : Math.min(...map.nodes.map((n) => n.x));
    const y0 = map.bounds_m ? 0 : Math.min(...map.nodes.map((n) => n.y));
    const [worldWidth, worldHeight] = map.bounds_m ?? [
      Math.max(1, Math.max(...map.nodes.map((n) => n.x)) - x0),
      Math.max(1, Math.max(...map.nodes.map((n) => n.y)) - y0),
    ];
    return { x0, y0, worldWidth, worldHeight };
  }, [map]);

  const computeView = useCallback(
    (width: number, height: number): ViewTransform => {
      const { x0, y0, worldWidth, worldHeight } = worldMetrics;
      const padLeft = 28;
      const padRight = 28;
      const padTop = 58;
      const padBottom = 66;
      const availW = Math.max(40, width - padLeft - padRight);
      const availH = Math.max(40, height - padTop - padBottom);
      const scale = Math.min(availW / (worldWidth || 1), availH / (worldHeight || 1)) * zoom;
      const [cx, cy] = center ?? [x0 + worldWidth / 2, y0 + worldHeight / 2];
      return {
        scale,
        cx,
        cy,
        x0,
        y0,
        worldWidth,
        worldHeight,
        centerX: padLeft + availW / 2,
        centerY: padTop + availH / 2,
      };
    },
    [worldMetrics, zoom, center],
  );

  // Decoupled DOM label placement (runs ONLY on map/zoom/pan/selection/queue changes, NOT 60fps!)
  const recomputeLabels = useCallback(() => {
    const mapView = mapViewRef.current;
    if (!mapView || !map?.nodes.length) {
      setPlaced([]);
      return;
    }
    const width = viewportSize.width || mapView.clientWidth;
    const height = viewportSize.height || mapView.clientHeight;
    if (!width || !height) return;

    const view = computeView(width, height);
    viewRef.current = view;
    const screen = (wx: number, wy: number): [number, number] => [
      view.centerX + (wx - view.cx) * view.scale,
      view.centerY - (wy - view.cy) * view.scale,
    ];

    const rawItems = map.nodes.map((node) => {
      const kindLower = String(node.kind ?? '').toLowerCase();
      const stationPort =
        ['station', 'service_dock'].includes(kindLower) ||
        /^(?:D_|dock_)/i.test(node.id);
      const important =
        stationPort || !['aisle', 'junction', 'intersection', 'traffic'].includes(kindLower);
      const [x, y] = screen(node.x, node.y);
      return { node, important, stationPort, x, y };
    });

    const hasAnyStationPort = rawItems.some((item) => item.stationPort);

    const priority = (item: { node: MapNode; important: boolean; stationPort: boolean }) =>
      (item.node.id === selectedNodeId ? 100 : 0) +
      (flaggedForLabelsRef.current.has(item.node.id) ? 20 : 0) +
      ((stationsForLabelsRef.current.get(item.node.id)?.queue.length ?? 0) > 0 ? 10 : 0) +
      (item.stationPort ? 4 : item.important ? 1 : 0);

    const ordered = [...rawItems].sort(
      (a, b) => priority(b) - priority(a) || a.node.id.localeCompare(b.node.id),
    );
    const accepted: Array<{ left: number; top: number; right: number; bottom: number }> = [];
    const nextPlaced: PlacedNode[] = [];

    for (const item of ordered) {
      const inside = item.x >= 0 && item.x <= width && item.y >= 0 && item.y <= height;
      const isSelected = item.node.id === selectedNodeId;
      const isFlagged = flaggedForLabelsRef.current.has(item.node.id);
      const hasQueue = (stationsForLabelsRef.current.get(item.node.id)?.queue.length ?? 0) > 0;
      const kindLower = String(item.node.kind ?? '').toLowerCase();
      const isJunctionLike =
        /^J_/.test(item.node.id) ||
        ['aisle', 'junction', 'intersection', 'traffic', 'wait_area', 'parking'].includes(kindLower);
      const suppressAtLowZoom =
        hasAnyStationPort &&
        zoom < 1.35 &&
        isJunctionLike &&
        !item.stationPort &&
        !isSelected &&
        !isFlagged &&
        !hasQueue;

      const measured = labelDimsRef.current.get(item.node.id);
      const estW = measured?.w ?? Math.ceil(item.node.id.length * 6.8 + 12);
      const estH = measured?.h ?? 20;

      const labelLeft = Math.round(item.x + 9);
      const labelOffset = /(?:^|_)IN(?:_|$)/.test(item.node.id) ? -14 : /(?:^|_)OUT(?:_|$)/.test(item.node.id) ? 14 : 0;
      const labelTop = Math.round(item.y - estH - 4 + labelOffset);
      const box = {
        left: labelLeft,
        top: labelTop,
        right: labelLeft + estW,
        bottom: labelTop + estH,
      };
      const collides =
        suppressAtLowZoom ||
        !inside ||
        box.left < 6 ||
        box.right > width - 6 ||
        box.top < 54 ||
        box.bottom > height - 62 ||
        accepted.some(
          (other) =>
            box.left < other.right + 4 &&
            box.right + 4 > other.left &&
            box.top < other.bottom + 3 &&
            box.bottom + 3 > other.top,
        );

      if (!collides) accepted.push(box);
      nextPlaced.push({
        node: item.node,
        important: item.important,
        x: item.x,
        y: item.y,
        inside,
        labelLeft,
        labelTop,
        labelVisible: !collides,
      });
    }

    mapView.dataset.scaleX = String(view.scale);
    mapView.dataset.scaleY = String(view.scale);
    mapView.dataset.zoom = String(zoom);
    mapView.dataset.scenario = map.scenario_id ?? 'legacy';
    mapView.dataset.nodes = String(rawItems.length);
    mapView.dataset.obstacles = String(
      (map.areas ?? []).filter((a) => ['exclusion', 'obstacle'].includes(a.kind)).length,
    );
    mapView.dataset.visibleLabels = String(accepted.length);
    mapView.dataset.heatmap = showHeatmap ? 'on' : 'off';

    setPlaced(nextPlaced);
  }, [map, viewportSize, computeView, zoom, selectedNodeId, labelPriorityKey, showHeatmap]);

  useEffect(() => {
    recomputeLabels();
  }, [recomputeLabels]);

  useEffect(() => {
    const mapView = mapViewRef.current;
    if (!mapView || !placed.length) return;
    let changed = false;
    mapView.querySelectorAll<HTMLElement>('.map-label:not([hidden])').forEach((el) => {
      const id = el.dataset.nodeId;
      if (!id) return;
      const rect = el.getBoundingClientRect();
      const prev = labelDimsRef.current.get(id);
      if (!prev || Math.abs(prev.w - rect.width) > 1 || Math.abs(prev.h - rect.height) > 1) {
        labelDimsRef.current.set(id, { w: Math.ceil(rect.width), h: Math.ceil(rect.height) });
        changed = true;
      }
    });
    if (changed) recomputeLabels();
  }, [placed, recomputeLabels]);

  // Ref snapshot of render inputs for zero-overhead RAF paint. Frame-derived fields
  // come from the imperative paint state: a throttled React commit must never drag
  // the canvas back to an older keyframe than the live channel already displayed.
  const renderStateRef = useRef({
    map,
    frame,
    motionModel: null as FrameMotionModel | null,
    mapIndex,
    stations,
    flaggedNodes,
    selectedNodeId,
    selectedAgvId,
    followAgv,
    showHeatmap,
    showRoutes,
    showTrails,
    showZones,
    lang,
    zoom,
    speed,
    viewportSize,
    lifecycle,
    computeView,
  });
  const paintStateNow = paintStateRef.current;
  renderStateRef.current = {
    map,
    frame: paintStateNow.frame ?? frame,
    motionModel: paintStateNow.motionModel,
    mapIndex,
    stations: paintStateNow.frame ? paintStateNow.stations : stations,
    flaggedNodes: paintStateNow.frame ? paintStateNow.flaggedNodes : flaggedNodes,
    selectedNodeId,
    selectedAgvId,
    followAgv,
    showHeatmap,
    showRoutes,
    showTrails,
    showZones,
    lang,
    zoom,
    speed,
    viewportSize,
    lifecycle,
    computeView,
  };

  const paintCanvas = useCallback((nowMs: number, animationFrame = false) => {
    const paintStarted = performance.now();
    const st = renderStateRef.current;
    const mapView = mapViewRef.current;
    const canvas = canvasRef.current;
    if (!mapView || !canvas || !st.map?.nodes.length) return;

    const width = st.viewportSize.width || mapView.clientWidth;
    const height = st.viewportSize.height || mapView.clientHeight;
    if (!width || !height) return;

    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const dpr = window.devicePixelRatio || 1;
    const pixelWidth = Math.round(width * dpr);
    const pixelHeight = Math.round(height * dpr);
    if (canvas.width !== pixelWidth) canvas.width = pixelWidth;
    if (canvas.height !== pixelHeight) canvas.height = pixelHeight;
    ctx.setTransform(pixelWidth / width, 0, 0, pixelHeight / height, 0, 0);

    // Advance the smooth phase-locked display clock at constant velocity behind
    // anchorSim (~1 keyframe jitter buffer). Eliminates ease-out lurch/brake
    // pulsation, hard-snap teleports, and stroboscopic ghosting.
    const clk = clockRef.current;
    const dtFrame =
      clk.lastPaintWall > 0 ? Math.min(0.05, Math.max(0, (nowMs - clk.lastPaintWall) / 1000)) : 0;
    clk.lastPaintWall = nowMs;
    if (st.lifecycle === 'running' && clk.anchorSim > 0) {
      const lag = clk.anchorSim - clk.displayT;
      const baseRate = clk.rate > 0 ? clk.rate : Math.max(1, st.speed || 60);
      // Buffer ~1.5 keyframes behind anchorSim so normal WS latency jitter never
      // starves displayT into hitting anchorSim and freezing vehicles.
      const targetLag = Math.max(0.5, Math.min(36, clk.spanEstimate * baseRate * 1.5));
      if (lag > Math.max(140, baseRate * 4.0)) {
        // Tab was backgrounded or large seek occurred — re-anchor cleanly at targetLag behind head.
        clk.displayT = Math.max(clk.displayT, clk.anchorSim - targetLag);
      } else if (lag > 1e-4 && dtFrame > 0) {
        let gain = 1.0;
        if (lag > targetLag * 1.35) {
          gain = Math.min(1.75, 1.0 + (lag / targetLag - 1.35) * 0.45);
        } else if (lag < targetLag * 0.55) {
          gain = Math.max(0.35, lag / (targetLag * 0.55));
        }
        clk.displayT = Math.min(clk.anchorSim, clk.displayT + dtFrame * baseRate * gain);
      }
    } else if (st.frame) {
      clk.displayT = st.frame.sim_time_s ?? 0;
    }

    const legacyAlpha =
      st.motionModel && !st.motionModel.isUnifiedReservations
        ? Math.max(0, Math.min(1, (nowMs - legacyTweenRef.current.frameAt) / 68))
        : 1;
    const scene = evaluateSceneAtTime(
      st.motionModel,
      st.mapIndex,
      clk.displayT,
      legacyTweenRef.current.prevXy,
      legacyAlpha,
      st.showTrails,
    );

    // Update legacy prevXy once tween finishes
    if (st.motionModel && !st.motionModel.isUnifiedReservations && legacyAlpha >= 0.99) {
      const nextPrev = new Map<string, XY>();
      for (const v of scene.vehicles) nextPrev.set(v.id, [v.x, v.y]);
      legacyTweenRef.current.prevXy = nextPrev;
    }

    // Gentle camera follow for selected AGV (throttled to ~8Hz to keep labels smooth)
    if (st.followAgv && st.selectedAgvId && nowMs - lastFollowSyncRef.current > 125) {
      const targetV = scene.vehicles.find((v) => v.id === st.selectedAgvId);
      if (targetV) {
        lastFollowSyncRef.current = nowMs;
        setCenter([targetV.x, targetV.y]);
      }
    }

    const view = st.computeView(width, height);
    viewRef.current = view;
    const screen = (wx: number, wy: number): [number, number] => [
      view.centerX + (wx - view.cx) * view.scale,
      view.centerY - (wy - view.cy) * view.scale,
    ];

    const [floorLeft, floorBottom] = screen(view.x0, view.y0);
    const floorW = view.worldWidth * view.scale;
    const floorH = view.worldHeight * view.scale;
    const floorTop = floorBottom - floorH;

    const roadWidth = Math.max(4, Math.min(11, view.scale * 1.18));
    if (!staticLayerRef.current) {
      const staticCanvas = document.createElement('canvas');
      const context = staticCanvas.getContext('2d');
      if (!context) return;
      staticLayerRef.current = { canvas: staticCanvas, context, map: null, key: '' };
    }
    const cache = staticLayerRef.current;
    const cacheKey = JSON.stringify([
      st.map.scenario_id, st.map.asset_sha256, st.map.layout_variant,
      st.map.nodes.length, st.map.edges.length,
      width, height, dpr, st.zoom, view.cx, view.cy, view.scale,
      st.showZones, st.lang,
    ]);
    const perf = perfRef.current;
    if (cache.map !== st.map || cache.key !== cacheKey) {
      cache.canvas.width = pixelWidth;
      cache.canvas.height = pixelHeight;
      const ctx = cache.context;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      // 1. Clean Light Drafting Backdrop
      const bgGrad = ctx.createLinearGradient(0, 0, 0, height);
      bgGrad.addColorStop(0, '#f3f6fb');
      bgGrad.addColorStop(1, '#eaf0f7');
      ctx.fillStyle = bgGrad;
      ctx.fillRect(0, 0, width, height);

      // 2. Workshop Floor Sheet + Crisp Metric Grid
      ctx.save();
      ctx.shadowColor = 'rgba(15, 23, 42, 0.08)';
      ctx.shadowBlur = 18;
      ctx.shadowOffsetY = 4;
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(floorLeft, floorTop, floorW, floorH);
      ctx.restore();

      ctx.save();
      ctx.beginPath();
      ctx.rect(floorLeft, floorTop, floorW, floorH);
      ctx.clip();

      const majorStep = view.worldWidth > 160 ? 20 : 10;
      const minorStep = majorStep / 2;

      ctx.lineWidth = 1;
      ctx.strokeStyle = 'rgba(15, 23, 42, 0.035)';
      ctx.beginPath();
      for (
        let gx = Math.ceil(view.x0 / minorStep) * minorStep;
        gx <= view.x0 + view.worldWidth;
        gx += minorStep
      ) {
        const [sx] = screen(gx, view.y0);
        ctx.moveTo(sx, floorTop);
        ctx.lineTo(sx, floorBottom);
      }
      for (
        let gy = Math.ceil(view.y0 / minorStep) * minorStep;
        gy <= view.y0 + view.worldHeight;
        gy += minorStep
      ) {
        const [, sy] = screen(view.x0, gy);
        ctx.moveTo(floorLeft, sy);
        ctx.lineTo(floorLeft + floorW, sy);
      }
      ctx.stroke();

      ctx.strokeStyle = 'rgba(2, 132, 199, 0.085)';
      ctx.beginPath();
      for (
        let gx = Math.ceil(view.x0 / majorStep) * majorStep;
        gx <= view.x0 + view.worldWidth;
        gx += majorStep
      ) {
        const [sx] = screen(gx, view.y0);
        ctx.moveTo(sx, floorTop);
        ctx.lineTo(sx, floorBottom);
      }
      for (
        let gy = Math.ceil(view.y0 / majorStep) * majorStep;
        gy <= view.y0 + view.worldHeight;
        gy += majorStep
      ) {
        const [, sy] = screen(view.x0, gy);
        ctx.moveTo(floorLeft, sy);
        ctx.lineTo(floorLeft + floorW, sy);
      }
      ctx.stroke();
      ctx.restore();

      // Floor perimeter + precision corner marks
      ctx.strokeStyle = '#cbd5e1';
      ctx.lineWidth = 1.25;
      ctx.strokeRect(floorLeft, floorTop, floorW, floorH);

      const bLen = Math.min(14, floorW * 0.08, floorH * 0.08);
      ctx.strokeStyle = '#0284c7';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(floorLeft, floorTop + bLen);
      ctx.lineTo(floorLeft, floorTop);
      ctx.lineTo(floorLeft + bLen, floorTop);
      ctx.moveTo(floorLeft + floorW - bLen, floorTop);
      ctx.lineTo(floorLeft + floorW, floorTop);
      ctx.lineTo(floorLeft + floorW, floorTop + bLen);
      ctx.moveTo(floorLeft, floorBottom - bLen);
      ctx.lineTo(floorLeft, floorBottom);
      ctx.lineTo(floorLeft + bLen, floorBottom);
      ctx.moveTo(floorLeft + floorW - bLen, floorBottom);
      ctx.lineTo(floorLeft + floorW, floorBottom);
      ctx.lineTo(floorLeft + floorW, floorBottom - bLen);
      ctx.stroke();

      // 3. Functional Areas, Obstacles, Exclusions + Zone Watermarks
      if (hatchCacheRef.current.ctx !== ctx) {
        hatchCacheRef.current = {
          ctx,
          obstacle: createDiagonalHatch(
            ctx,
            'rgba(100, 116, 139, 0.25)',
            'rgba(226, 232, 240, 0.72)',
            8,
          ),
          exclusion: createDiagonalHatch(
            ctx,
            'rgba(225, 29, 72, 0.25)',
            'rgba(255, 228, 230, 0.65)',
            7,
          ),
        };
      }

      for (const area of st.map.areas ?? []) {
        if (!area.polygon?.length) continue;
        ctx.beginPath();
        let minSx = Number.POSITIVE_INFINITY;
        let maxSx = Number.NEGATIVE_INFINITY;
        let minSy = Number.POSITIVE_INFINITY;
        let maxSy = Number.NEGATIVE_INFINITY;
        area.polygon.forEach(([px, py], i) => {
          const [sx, sy] = screen(px, py);
          if (sx < minSx) minSx = sx;
          if (sx > maxSx) maxSx = sx;
          if (sy < minSy) minSy = sy;
          if (sy > maxSy) maxSy = sy;
          if (i === 0) ctx.moveTo(sx, sy);
          else ctx.lineTo(sx, sy);
        });
        ctx.closePath();

        if (area.kind === 'exclusion') {
          ctx.fillStyle = hatchCacheRef.current.exclusion ?? 'rgba(255, 228, 230, 0.72)';
          ctx.fill();
          ctx.strokeStyle = 'rgba(225, 29, 72, 0.78)';
          ctx.lineWidth = 1.2;
          ctx.stroke();
        } else if (area.kind === 'obstacle') {
          ctx.fillStyle = hatchCacheRef.current.obstacle ?? 'rgba(226, 232, 240, 0.85)';
          ctx.fill();
          ctx.strokeStyle = '#64748b';
          ctx.lineWidth = 1;
          ctx.stroke();
        } else if (area.kind === 'traffic') {
          ctx.fillStyle = 'rgba(241, 245, 249, 0.75)';
          ctx.fill();
          ctx.strokeStyle = 'rgba(148, 163, 184, 0.35)';
          ctx.lineWidth = 0.8;
          ctx.stroke();
        } else {
          const aid = (area.id ?? '').toUpperCase();
          const zoneTint = aid.includes('BOGIE')
            ? 'rgba(124, 58, 237, 0.055)'
            : aid.includes('WHEELSET')
              ? 'rgba(13, 148, 136, 0.055)'
              : aid.includes('BRAKE')
                ? 'rgba(217, 119, 6, 0.055)'
                : aid.includes('ASSEMBLY')
                  ? 'rgba(5, 150, 105, 0.055)'
                  : 'rgba(14, 165, 233, 0.06)';
          ctx.fillStyle = zoneTint;
          ctx.fill();
          ctx.save();
          ctx.setLineDash([4, 3]);
          ctx.strokeStyle = 'rgba(2, 132, 199, 0.3)';
          ctx.lineWidth = 1;
          ctx.stroke();
          ctx.restore();
        }

        if (st.showZones && maxSx - minSx > 56 && maxSy - minSy > 22) {
          const label = formatAreaWatermark(area, st.lang);
          if (label) {
            const [cxW, cyW] = polygonCentroid(area.polygon);
            const [lx, ly] = screen(cxW, cyW);
            ctx.save();
            ctx.font = '600 10px "PingFang SC", "Microsoft YaHei UI", "Segoe UI", sans-serif';
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.fillStyle =
              area.kind === 'exclusion'
                ? 'rgba(190, 18, 60, 0.62)'
                : area.kind === 'obstacle'
                  ? 'rgba(71, 85, 105, 0.65)'
                  : 'rgba(15, 23, 42, 0.36)';
            ctx.fillText(label, lx, ly, Math.max(44, maxSx - minSx - 12));
            ctx.restore();
          }
        }
      }

      // 4. Authored Guide-Path Road Network (uses centerline_m ?? centerline!)
      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';

      // Road casing pass
      ctx.strokeStyle = 'rgba(148, 163, 184, 0.28)';
      ctx.lineWidth = roadWidth;
      ctx.beginPath();
      for (const { geom } of st.mapIndex.allEdgeGeoms) {
        geom.points.forEach(([px, py], i) => {
          const [sx, sy] = screen(px, py);
          if (i === 0) ctx.moveTo(sx, sy);
          else ctx.lineTo(sx, sy);
        });
      }
      ctx.stroke();

      // Road center guidewire pass
      ctx.strokeStyle = 'rgba(2, 132, 199, 0.45)';
      ctx.lineWidth = 1.25;
      ctx.beginPath();
      for (const { geom } of st.mapIndex.allEdgeGeoms) {
        geom.points.forEach(([px, py], i) => {
          const [sx, sy] = screen(px, py);
          if (i === 0) ctx.moveTo(sx, sy);
          else ctx.lineTo(sx, sy);
        });
      }
      ctx.stroke();

      // Subtle directional chevrons along longer edges
      ctx.strokeStyle = 'rgba(3, 105, 161, 0.42)';
      ctx.lineWidth = 1.05;
      for (const { geom } of st.mapIndex.allEdgeGeoms) {
        if (geom.points.length < 2) continue;
        const midIdx = Math.floor((geom.points.length - 1) / 2);
        const [ax, ay] = screen(geom.points[midIdx][0], geom.points[midIdx][1]);
        const [bx, by] = screen(geom.points[midIdx + 1][0], geom.points[midIdx + 1][1]);
        if (Math.hypot(bx - ax, by - ay) < 42) continue;
        const mx = (ax + bx) / 2;
        const my = (ay + by) / 2;
        const ang = Math.atan2(by - ay, bx - ax);
        const sz = 3.4;
        ctx.beginPath();
        ctx.moveTo(mx - sz * Math.cos(ang - 0.55), my - sz * Math.sin(ang - 0.55));
        ctx.lineTo(mx, my);
        ctx.lineTo(mx - sz * Math.cos(ang + 0.55), my - sz * Math.sin(ang + 0.55));
        ctx.stroke();
      }
      // 4b. Static node base geometry (aisle dots + idle station squares).
      // Only map/zoom/pan depend on this, so queue or bay activity never invalidates
      // the layer: each animation frame repaints just halos, queues, rings and AGVs.
      for (const node of st.map.nodes) {
        const stationPort =
          ['station', 'service_dock'].includes(node.kind) ||
          (/^D_/.test(node.id) && (/(?:^|_)IN(?:_|$)/.test(node.id) || /(?:^|_)OUT(?:_|$)/.test(node.id)));
        const important = stationPort || !['AISLE', 'junction', 'intersection', 'traffic'].includes(node.kind);
        const [x, y] = screen(node.x, node.y);
        const accent = stageAccent(node.id, node.kind, stationStageByIdRef.current.get(node.id));
        if (important) {
          const s = node.kind === 'BUFFER' ? 9.5 : 7.8;
          drawRoundedRect(ctx, x - s / 2, y - s / 2, s, s, node.kind === 'BUFFER' ? 3 : 2.2);
          ctx.fillStyle = accent.fill;
          ctx.fill();
          ctx.strokeStyle = '#ffffff';
          ctx.lineWidth = 1.4;
          ctx.stroke();
        } else {
          ctx.beginPath();
          ctx.arc(x, y, 2.4, 0, Math.PI * 2);
          ctx.fillStyle = '#94a3b8';
          ctx.fill();
        }
      }

      cache.map = st.map;
      cache.key = cacheKey;
      perf.stats.staticCacheMisses += 1;
    } else {
      perf.stats.staticCacheHits += 1;
    }
    ctx.drawImage(cache.canvas, 0, 0, width, height);

    // 4a. Optional Spatial Congestion Heatmap Underlay
    const heatmap = st.frame?.corridor_wait_heatmap;
    if (st.showHeatmap && heatmap && heatmap.max_waiting_s > 0) {
      ctx.save();
      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';
      for (const corr of heatmap.corridors) {
        if (corr.waiting_s <= 0 || corr.intensity <= 0) continue;
        const geom =
          st.mapIndex.edgePolylines.get(`${corr.src}|${corr.dst}`) ??
          st.mapIndex.edgePolylines.get(`${corr.dst}|${corr.src}`);
        const a = st.mapIndex.nodesById.get(corr.src);
        const b = st.mapIndex.nodesById.get(corr.dst);
        const line: XY[] | null = geom
          ? geom.points
          : a && b
            ? [
                [a.x, a.y],
                [b.x, b.y],
              ]
            : null;
        if (!line || line.length < 2) continue;
        const intensity = Math.max(0, Math.min(1, corr.intensity));
        ctx.beginPath();
        line.forEach(([px, py], i) => {
          const [sx, sy] = screen(px, py);
          if (i === 0) ctx.moveTo(sx, sy);
          else ctx.lineTo(sx, sy);
        });
        ctx.strokeStyle = heatColor(intensity, 0.16 + 0.22 * intensity);
        ctx.lineWidth = roadWidth + 8 + 10 * intensity;
        ctx.stroke();

        ctx.strokeStyle = heatColor(intensity, 0.38 + 0.34 * intensity);
        ctx.lineWidth = roadWidth + 2 + 3 * intensity;
        ctx.stroke();
      }
      for (const hNode of heatmap.nodes) {
        if (hNode.waiting_s <= 0 || hNode.intensity <= 0) continue;
        const node = st.mapIndex.nodesById.get(hNode.id);
        if (!node) continue;
        const [nx, ny] = screen(node.x, node.y);
        const intensity = Math.max(0, Math.min(1, hNode.intensity));
        const radius = 14 + 18 * intensity;
        const grad = ctx.createRadialGradient(nx, ny, 2, nx, ny, radius);
        grad.addColorStop(0, heatColor(intensity, 0.44 + 0.28 * intensity));
        grad.addColorStop(0.55, heatColor(intensity, 0.2 + 0.14 * intensity));
        grad.addColorStop(1, heatColor(intensity, 0));
        ctx.beginPath();
        ctx.arc(nx, ny, radius, 0, Math.PI * 2);
        ctx.fillStyle = grad;
        ctx.fill();
      }
      ctx.restore();
    }

    // 5. Active Carrier Reserved Routes & Motion Wake Trails
    if (st.showRoutes) {
      for (const v of scene.vehicles) {
        const isSel = v.id === st.selectedAgvId;
        if (v.routeAhead.length >= 2 && (v.moving || isSel)) {
          ctx.save();
          ctx.lineCap = 'round';
          ctx.lineJoin = 'round';
          ctx.beginPath();
          v.routeAhead.forEach(([px, py], i) => {
            const [sx, sy] = screen(px, py);
            if (i === 0) ctx.moveTo(sx, sy);
            else ctx.lineTo(sx, sy);
          });
          if (isSel) {
            ctx.strokeStyle = 'rgba(245, 158, 11, 0.28)';
            ctx.lineWidth = roadWidth + 3;
            ctx.stroke();
            ctx.strokeStyle = '#d97706';
            ctx.lineWidth = 2.6;
            ctx.setLineDash([7, 4]);
            ctx.stroke();
          } else if (v.phase === 'CARRYING') {
            const cCol = COMPONENT_COLORS[v.component ?? ''] ?? COMPONENT_COLORS.coupler;
            ctx.strokeStyle = cCol.trail;
            ctx.lineWidth = 2.1;
            ctx.stroke();
          } else {
            ctx.strokeStyle = 'rgba(2, 132, 199, 0.34)';
            ctx.lineWidth = 1.5;
            ctx.setLineDash([4, 4]);
            ctx.stroke();
          }
          ctx.restore();
        }

        // Soft fading wake trail behind moving vehicles. Opt-in only: stacked
        // translucent wakes are what reads as ghosting/smearing on a live map.
        if (st.showTrails && v.trailBehind.length >= 2 && v.moving) {
          ctx.save();
          ctx.lineCap = 'round';
          const nPts = v.trailBehind.length;
          const compHex =
            v.phase === 'CARRYING'
              ? (COMPONENT_COLORS[v.component ?? '']?.fill ?? '#0284c7')
              : '#0ea5e9';
          for (let i = 1; i < nPts; i += 1) {
            const frac = i / nPts;
            const [x0, y0] = screen(v.trailBehind[i - 1][0], v.trailBehind[i - 1][1]);
            const [x1, y1] = screen(v.trailBehind[i][0], v.trailBehind[i][1]);
            ctx.beginPath();
            ctx.moveTo(x0, y0);
            ctx.lineTo(x1, y1);
            ctx.globalAlpha = 0.08 + frac * 0.36;
            ctx.strokeStyle = compHex;
            ctx.lineWidth = 1.4 + frac * 2.4;
            ctx.stroke();
          }
          ctx.restore();
        }
      }
    }

    // 6. Living Workstation Overlays (base node geometry is cached in the static layer)
    const pulsePhase = (Math.sin(nowMs / 360) + 1) * 0.5;
    for (const node of st.map.nodes) {
      const queueLen = st.stations.get(node.id)?.queue.length ?? 0;
      const flagged = st.flaggedNodes.has(node.id);
      const isSelected = node.id === st.selectedNodeId;
      const activeBay = scene.activeBays.get(node.id);
      if (!flagged && !activeBay && !isSelected && queueLen === 0) continue;
      const stationPort =
        ['station', 'service_dock'].includes(node.kind) ||
        (/^D_/.test(node.id) && (/(?:^|_)IN(?:_|$)/.test(node.id) || /(?:^|_)OUT(?:_|$)/.test(node.id)));
      const important = stationPort || !['AISLE', 'junction', 'intersection', 'traffic'].includes(node.kind);
      const [x, y] = screen(node.x, node.y);
      const accent = stageAccent(
        node.id,
        node.kind,
        activeBay?.stage ?? stationStageByIdRef.current.get(node.id),
      );

      if (flagged) {
        ctx.beginPath();
        ctx.arc(x, y, 12.5 + pulsePhase * 2, 0, Math.PI * 2);
        ctx.fillStyle = 'rgba(225, 29, 72, 0.14)';
        ctx.fill();
        ctx.strokeStyle = '#e11d48';
        ctx.lineWidth = 1.6;
        ctx.stroke();
      }

      if (activeBay) {
        // Living workstation halo + one completion arc per concurrent wagon
        const ringR = 11.5;
        ctx.beginPath();
        ctx.arc(x, y, ringR + 2.5 + pulsePhase * 2.2, 0, Math.PI * 2);
        ctx.fillStyle = accent.tint;
        ctx.fill();

        const bayWagons = activeBay.activeWagons;
        if (bayWagons.length > 1) {
          // Concurrent slots: 2π is split into N clean arcs separated by small gaps,
          // each wagon getting its own track + filled progress arc (alternating shade).
          const gapRad = 0.14;
          const slotRad = Math.max(
            0.06,
            (Math.PI * 2 - gapRad * bayWagons.length) / bayWagons.length,
          );
          ctx.save();
          ctx.lineCap = 'round';
          for (let i = 0; i < bayWagons.length; i += 1) {
            const wagon = bayWagons[i];
            const slotStart = -Math.PI / 2 + i * (slotRad + gapRad);
            ctx.globalAlpha = 1;
            ctx.beginPath();
            ctx.arc(x, y, ringR, slotStart, slotStart + slotRad);
            ctx.strokeStyle = 'rgba(148, 163, 184, 0.34)';
            ctx.lineWidth = 2.4;
            ctx.stroke();

            ctx.beginPath();
            ctx.arc(
              x,
              y,
              ringR,
              slotStart,
              slotStart + Math.max(0.04, Math.min(1, wagon.progress)) * slotRad,
            );
            ctx.globalAlpha = i % 2 === 0 ? 1 : 0.62;
            ctx.strokeStyle = accent.ring;
            ctx.lineWidth = 2.6;
            ctx.stroke();
          }
          ctx.restore();

          if (view.scale >= 3.2) {
            const cap = activeBay.slotCapacity ?? 0;
            const head = cap > 1 ? `${bayWagons.length}/${cap}` : `×${bayWagons.length}`;
            const tags = bayWagons
              .slice(0, 2)
              .map((wagon) => (/^w/i.test(wagon.wagonId) ? wagon.wagonId.toUpperCase() : `W${wagon.wagonId}`));
            const extra = bayWagons.length > tags.length ? ` +${bayWagons.length - tags.length}` : '';
            drawDockPill(ctx, x, y, `${head} · ${tags.join(',')}${extra}`, accent.fill);
          }
        } else {
          ctx.beginPath();
          ctx.arc(x, y, ringR, 0, Math.PI * 2);
          ctx.strokeStyle = 'rgba(148, 163, 184, 0.35)';
          ctx.lineWidth = 2.4;
          ctx.stroke();

          ctx.beginPath();
          ctx.arc(
            x,
            y,
            ringR,
            -Math.PI / 2,
            -Math.PI / 2 + Math.max(0.08, activeBay.progress) * Math.PI * 2,
          );
          ctx.strokeStyle = accent.ring;
          ctx.lineWidth = 2.6;
          ctx.lineCap = 'round';
          ctx.stroke();

          if (activeBay.wagonId && view.scale >= 3.6) {
            const tag = /^w/i.test(activeBay.wagonId)
              ? activeBay.wagonId.toUpperCase()
              : `W${activeBay.wagonId}`;
            drawDockPill(ctx, x, y, tag, accent.fill);
          }
        }
      }

      if (queueLen > 0) {
        ctx.beginPath();
        ctx.arc(x, y, 9.8, 0, Math.PI * 2);
        ctx.fillStyle = 'rgba(245, 158, 11, 0.2)';
        ctx.fill();
        ctx.strokeStyle = '#d97706';
        ctx.lineWidth = 1.5;
        ctx.stroke();
        if (important) {
          // Queued stations flip to amber; this is the only square drawn per frame.
          const s = node.kind === 'BUFFER' ? 9.5 : 8.8;
          drawRoundedRect(ctx, x - s / 2, y - s / 2, s, s, node.kind === 'BUFFER' ? 3 : 2.2);
          ctx.fillStyle = '#f59e0b';
          ctx.fill();
          ctx.strokeStyle = '#ffffff';
          ctx.lineWidth = 1.4;
          ctx.stroke();
        }
      }

      if (isSelected) {
        ctx.beginPath();
        ctx.arc(x, y, 14, 0, Math.PI * 2);
        ctx.strokeStyle = '#0284c7';
        ctx.lineWidth = 2.2;
        ctx.stroke();
      }
    }

    // 6b. Active IN -> OUT flowline span: while an IN dock is processing, its paired
    //     OUT dock is linked by a translucent dashed ribbon with moving chevrons so the
    //     continuous flowline that is currently operating is immediately readable.
    const flowPairs = flowlinePairsRef.current;
    if (flowPairs.length > 0) {
      const flowTimeS = clk.displayT;
      for (const pair of flowPairs) {
        const inBay = scene.activeBays.get(pair.inId);
        if (!inBay || inBay.activeWagons.length === 0) continue;
        const inNode = st.mapIndex.nodesById.get(pair.inId);
        const outNode = st.mapIndex.nodesById.get(pair.outId);
        if (!inNode || !outNode) continue;
        const [fxs, fys] = screen(inNode.x, inNode.y);
        const [txs, tys] = screen(outNode.x, outNode.y);
        const fdx = txs - fxs;
        const fdy = tys - fys;
        const flen = Math.hypot(fdx, fdy);
        if (flen < 10) continue;
        const flowAccent = stageAccent(inNode.id, inNode.kind, inBay.stage);
        const ux = fdx / flen;
        const uy = fdy / flen;
        ctx.save();
        ctx.lineCap = 'round';
        ctx.strokeStyle = hexToRgba(flowAccent.ring, 0.35);
        ctx.lineWidth = 2.4;
        ctx.setLineDash([7, 5]);
        ctx.lineDashOffset = -((flowTimeS * 9) % 12);
        ctx.beginPath();
        ctx.moveTo(fxs + ux * 7, fys + uy * 7);
        ctx.lineTo(txs - ux * 7, tys - uy * 7);
        ctx.stroke();
        ctx.setLineDash([]);
        const flowAngle = Math.atan2(fdy, fdx);
        for (let i = 0; i < 3; i += 1) {
          const u = (flowTimeS * 0.28 + i / 3) % 1;
          const px = fxs + fdx * u;
          const py = fys + fdy * u;
          ctx.beginPath();
          ctx.moveTo(px + Math.cos(flowAngle) * 3.6, py + Math.sin(flowAngle) * 3.6);
          ctx.lineTo(px + Math.cos(flowAngle + 2.5) * 3.6, py + Math.sin(flowAngle + 2.5) * 3.6);
          ctx.lineTo(px + Math.cos(flowAngle - 2.5) * 3.6, py + Math.sin(flowAngle - 2.5) * 3.6);
          ctx.closePath();
          ctx.fillStyle = flowAccent.ring;
          ctx.globalAlpha = 0.78;
          ctx.fill();
        }
        ctx.restore();
      }
    }

    // 7. AGV Fleet Rendering (60fps smooth oriented chassis + cargo + parking pods!)
    const hits: ScreenVehicleHit[] = [];
    const parkedClusters = new Map<string, { sx: number; sy: number; list: EvaluatedVehicle[] }>();
    const drawSingleVehicles: Array<{ v: EvaluatedVehicle; sx: number; sy: number }> = [];

    for (const v of scene.vehicles) {
      const [sx, sy] = screen(v.x, v.y);
      if (v.phase === 'IDLE' && !v.moving && v.id !== st.selectedAgvId) {
        const key = `${Math.round(sx / 8)},${Math.round(sy / 8)}`;
        const cluster = parkedClusters.get(key);
        if (!cluster) parkedClusters.set(key, { sx, sy, list: [v] });
        else cluster.list.push(v);
      } else {
        drawSingleVehicles.push({ v, sx, sy });
      }
    }

    // Draw parked staging pods (auto-unfurl neatly when zoomed in!)
    for (const cluster of parkedClusters.values()) {
      if (cluster.list.length === 1) {
        drawSingleVehicles.push({ v: cluster.list[0], sx: cluster.sx, sy: cluster.sy });
      } else if (st.zoom >= 1.55 && cluster.list.length <= 16) {
        const cols = Math.ceil(Math.sqrt(cluster.list.length));
        const spacingX = 15;
        const spacingY = 10;
        cluster.list.forEach((v, idx) => {
          const col = idx % cols;
          const row = Math.floor(idx / cols);
          const ox = (col - (cols - 1) / 2) * spacingX;
          const oy = (row - (Math.ceil(cluster.list.length / cols) - 1) / 2) * spacingY;
          drawSingleVehicles.push({ v, sx: cluster.sx + ox, sy: cluster.sy + oy });
        });
      } else {
        const count = cluster.list.length;
        const r = Math.min(13, 8.2 + Math.log2(count) * 1.45);
        ctx.save();
        ctx.beginPath();
        ctx.arc(cluster.sx, cluster.sy, r + 3.2, 0, Math.PI * 2);
        ctx.fillStyle = 'rgba(71, 85, 105, 0.14)';
        ctx.fill();

        ctx.beginPath();
        ctx.arc(cluster.sx, cluster.sy, r, 0, Math.PI * 2);
        ctx.fillStyle = '#f8fafc';
        ctx.fill();
        ctx.strokeStyle = '#475569';
        ctx.lineWidth = 2;
        ctx.stroke();

        ctx.fillStyle = '#1e293b';
        ctx.font = '700 9.5px "JetBrains Mono", Consolas, monospace';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(String(count), cluster.sx, cluster.sy + 0.5);
        ctx.restore();
        hits.push({ vehicle: cluster.list[0], sx: cluster.sx, sy: cluster.sy, radius: r + 3 });
      }
    }

    // Draw individual vehicles (IDLE first, then TO_PICKUP/RETURNING, then CARRYING/LOADING/SELECTED on top)
    const zOrder = (v: EvaluatedVehicle) =>
      v.id === st.selectedAgvId
        ? 5
        : v.phase === 'CARRYING'
          ? 4
          : v.phase === 'LOADING' || v.phase === 'UNLOADING'
            ? 3
            : v.moving
              ? 2
              : 1;
    drawSingleVehicles.sort((a, b) => zOrder(a.v) - zOrder(b.v));

    for (const { v, sx, sy } of drawSingleVehicles) {
      const isSelected = v.id === st.selectedAgvId;
      const isObserved = v.phase === 'OBSERVED';
      const isCarrying = v.phase === 'CARRYING';
      const isDocking = v.phase === 'LOADING' || v.phase === 'UNLOADING';
      const isReturning = v.phase === 'RETURNING';
      const isIdle = v.phase === 'IDLE';
      const compStyle = COMPONENT_COLORS[v.component ?? ''] ?? COMPONENT_COLORS.coupler;

      const { w, h } = vehicleDimensions(v.vehicleClass, st.zoom);
      const borderCol = isSelected
        ? '#f59e0b'
        : isObserved
          ? '#d97706'
          : isCarrying
            ? compStyle.stroke
            : isDocking
              ? v.phase === 'LOADING'
                ? '#f59e0b'
                : '#10b981'
              : isReturning
                ? '#14b8a6'
                : isIdle
                  ? '#64748b'
                  : '#0284c7';

      ctx.save();
      ctx.translate(sx, sy);

      // Selected / docking / observed animated halo
      if (isSelected) {
        ctx.beginPath();
        ctx.arc(0, 0, Math.max(w, h) * 0.95 + pulsePhase * 3, 0, Math.PI * 2);
        ctx.fillStyle = 'rgba(245, 158, 11, 0.2)';
        ctx.fill();
        ctx.strokeStyle = '#d97706';
        ctx.lineWidth = 2;
        ctx.stroke();
      } else if (isDocking) {
        ctx.beginPath();
        ctx.arc(0, 0, Math.max(w, h) * 0.8 + pulsePhase * 3.5, 0, Math.PI * 2);
        ctx.strokeStyle =
          v.phase === 'LOADING'
            ? `rgba(245, 158, 11, ${(0.85 - pulsePhase * 0.45).toFixed(2)})`
            : `rgba(16, 185, 129, ${(0.85 - pulsePhase * 0.45).toFixed(2)})`;
        ctx.lineWidth = 2;
        ctx.stroke();
      } else if (isObserved) {
        ctx.beginPath();
        ctx.arc(0, 0, 10 + pulsePhase * 6, 0, Math.PI * 2);
        ctx.strokeStyle = `rgba(217, 119, 6, ${(0.75 - pulsePhase * 0.5).toFixed(2)})`;
        ctx.lineWidth = 1.8;
        ctx.stroke();
      }

      if (v.yawDeg != null && Number.isFinite(v.yawDeg)) {
        ctx.rotate((-v.yawDeg * Math.PI) / 180);
      }

      // Soft contact shadow
      ctx.fillStyle = 'rgba(15, 23, 42, 0.22)';
      drawRoundedRect(ctx, -w / 2 + 1, -h / 2 + 1.4, w, h, 2.6);
      ctx.fill();

      // Main AGV chassis
      drawRoundedRect(ctx, -w / 2, -h / 2, w, h, 2.5);
      ctx.fillStyle = isIdle ? '#334155' : '#0f172a';
      ctx.fill();
      ctx.strokeStyle = borderCol;
      ctx.lineWidth = isSelected ? 2.2 : 1.65;
      ctx.stroke();

      // Front directional LED visor
      ctx.fillStyle = isObserved
        ? '#fbbf24'
        : isCarrying
          ? compStyle.stroke
          : isIdle
            ? '#94a3b8'
            : '#38bdf8';
      ctx.fillRect(w / 2 - 2.6, -h / 2 + 1.6, 1.8, h - 3.2);

      // Mounted color-coded cargo block when CARRYING!
      if (isCarrying) {
        const cw = w * 0.54;
        const ch = h * 0.64;
        drawRoundedRect(ctx, -w * 0.34, -ch / 2, cw, ch, 1.4);
        ctx.fillStyle = compStyle.fill;
        ctx.fill();
        ctx.strokeStyle = '#ffffff';
        ctx.lineWidth = 0.85;
        ctx.stroke();
      }

      ctx.restore();
      hits.push({ vehicle: v, sx, sy, radius: Math.max(10, w * 0.72) });
    }

    screenVehiclesRef.current = hits;

    // 8. Metric Engineering Scale Bar (bottom-left of floor sheet)
    const desiredPx = 76;
    const rawMeters = desiredPx / Math.max(0.01, view.scale);
    const niceSteps = [1, 2, 5, 10, 20, 25, 50, 100];
    const barMeters = niceSteps.find((m) => m >= rawMeters) ?? 100;
    const barPx = barMeters * view.scale;
    if (barPx >= 28 && barPx <= width * 0.25) {
      const bx = Math.max(14, floorLeft + 10);
      const by = Math.min(height - 54, floorBottom - 10);
      ctx.save();
      ctx.strokeStyle = '#334155';
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.moveTo(bx, by - 4);
      ctx.lineTo(bx, by);
      ctx.lineTo(bx + barPx, by);
      ctx.lineTo(bx + barPx, by - 4);
      ctx.stroke();
      ctx.font = '600 9.5px "JetBrains Mono", Consolas, monospace';
      ctx.fillStyle = '#475569';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'bottom';
      ctx.fillText(`${barMeters} m`, bx + barPx / 2, by - 2);
      ctx.restore();
    }

    // Update live DOM telemetry attributes ONLY when values actually change (zero per-frame DOM thrash)
    const ds = lastDatasetRef.current;
    const vStr = String(scene.vehicles.length);
    if (ds.vehicles !== vStr) { ds.vehicles = vStr; mapView.dataset.vehicles = vStr; }
    const mStr = String(scene.movingCount);
    if (ds.moving !== mStr) { ds.moving = mStr; mapView.dataset.moving = mStr; }
    const cStr = String(scene.carryingCount);
    if (ds.carrying !== cStr) { ds.carrying = cStr; mapView.dataset.carrying = cStr; }
    const bStr = String(scene.activeBays.size);
    if (ds.activeBays !== bStr) { ds.activeBays = bStr; mapView.dataset.activeBays = bStr; }
    const hmStr = String(st.frame?.corridor_wait_heatmap?.max_waiting_s ?? 0);
    if (ds.heatmapMaxWait !== hmStr) { ds.heatmapMaxWait = hmStr; mapView.dataset.heatmapMaxWait = hmStr; }
    perf.samples.push(performance.now() - paintStarted);
    if (perf.samples.length > 240) perf.samples.shift();
    if (animationFrame) {
      perf.frameTimes.push(nowMs);
      if (perf.frameTimes.length > 240) perf.frameTimes.shift();
    }
    perf.frames += 1;
    if (perf.frames % 30 === 0) {
      const sorted = [...perf.samples].sort((a, b) => a - b);
      perf.stats.paintMs = {
        avg: perf.samples.reduce((sum, value) => sum + value, 0) / perf.samples.length,
        p95: sorted[Math.ceil(sorted.length * 0.95) - 1],
      };
      const span = perf.frameTimes[perf.frameTimes.length - 1] - perf.frameTimes[0];
      perf.stats.fps = span > 0 ? ((perf.frameTimes.length - 1) * 1000) / span : 0;
    }
    window.__AMR_CANVAS_PERF__ = perf.stats;
  }, []);

  // Commit one wire keyframe into the paint state. Every raw WS frame lands here
  // imperatively (zero React work); the throttled `frame` prop is the fallback path
  // for initial sessions, replay/legacy sources and ~5 Hz React commits.
  const commitFrame = useCallback(
    (next: FramePayload | null, force = false) => {
      const paintState = paintStateRef.current;
      const prev = paintState.frame;
      const same = next === prev;
      if (!force && same) return;
      if (
        !same &&
        next &&
        prev &&
        next.session_id === prev.session_id &&
        !next.snapshot_reset &&
        (next.frame_seq ?? 0) < (prev.frame_seq ?? 0)
      ) {
        // A throttled React commit may trail the imperative live channel: never let
        // an older keyframe drag the canvas backwards.
        return;
      }

      const now = performance.now();
      const clk = clockRef.current;

      if (!next) {
        clk.sessionId = null;
        clk.prevSim = 0;
        clk.anchorSim = 0;
        clk.displayT = 0;
        clk.rate = 0;
        clk.spanEstimate = 0.045;
        clk.lastPaintWall = now;
        extraLaneAnchorsRef.current.clear();
        paintState.frame = null;
        paintState.motionModel = null;
        paintState.stations = new Map();
        paintState.flaggedNodes = new Set();
        paintState.activeBays = 0;
        paintState.selectedVehicle = null;
        activeBaysRef.current = 0;
        lastSceneRef.current = null;
        setLiveHud({
          moving: 0,
          carrying: 0,
          activeBays: 0,
          activeWagonCount: 0,
          nextDispatchS: null,
          selectedVehicle: null,
        });
        paintCanvas(now);
        return;
      }

      const simT = next.sim_time_s ?? 0;
      const isReset =
        clk.sessionId !== next.session_id ||
        Boolean(next.snapshot_reset) ||
        simT < clk.lastFrameSim - 0.5;
      const rawModel = buildFrameMotionModel(next, mapIndexRef.current, extraLaneAnchorsRef.current);
      if (extraLaneAnchorsRef.current.size > 512) {
        const anchorCutoff = Math.min(clk.displayT, simT) - 300;
        for (const [k, v] of extraLaneAnchorsRef.current) {
          if (v < anchorCutoff) extraLaneAnchorsRef.current.delete(k);
        }
      }
      const model = isReset
        ? rawModel
        : mergeFrameMotionModel(
            paintState.motionModel,
            rawModel,
            mapIndexRef.current,
            Math.min(clk.displayT, clk.lastFrameSim) - 24,
            clk.displayT,
          );

      if (!same) {
        if (isReset) {
          extraLaneAnchorsRef.current.clear();
          clk.sessionId = next.session_id;
          clk.prevSim = simT;
          clk.anchorSim = simT;
          clk.anchorWall = now;
          clk.displayT = simT;
          clk.lastFrameWall = now;
          clk.lastFrameSim = simT;
          clk.lastPaintWall = now;
          clk.spanEstimate = 0.045;
          clk.rate = Math.max(0, renderStateRef.current.speed || 0);
          legacyTweenRef.current = { prevXy: new Map(), frameAt: now, sessionId: next.session_id };
        } else {
          const dtWall = Math.max(0.008, (now - clk.lastFrameWall) / 1000);
          const dtSim = simT - clk.lastFrameSim;
          clk.prevSim = Math.min(clk.lastFrameSim, simT);
          clk.anchorSim = Math.max(clk.anchorSim, simT);
          clk.anchorWall = now;
          if (dtSim > 0) {
            const obsRate = dtSim / dtWall;
            clk.rate = clk.rate > 0 ? clk.rate * 0.72 + obsRate * 0.28 : obsRate;
          }
          clk.spanEstimate = Math.min(0.45, Math.max(0.02, clk.spanEstimate * 0.78 + Math.min(0.45, dtWall) * 0.22));
          clk.lastFrameWall = now;
          clk.lastFrameSim = simT;
          // Never hard-snap displayT forward to prevSim during live streaming: the RAF
          // phase-locked chase clock glides continuously across keyframes with zero teleports.
          if (clk.displayT > clk.anchorSim) clk.displayT = clk.anchorSim;

          if (model && !model.isUnifiedReservations) {
            const prevMap = new Map<string, XY>();
            for (const carrier of model.carriers) {
              if (carrier.fallbackXy) prevMap.set(carrier.id, carrier.fallbackXy);
            }
            legacyTweenRef.current.frameAt = now;
            if (legacyTweenRef.current.prevXy.size === 0) {
              legacyTweenRef.current.prevXy = prevMap;
            }
          }
        }
      }

      paintState.frame = next;
      paintState.motionModel = model;
      paintState.stations = new Map((next.stations ?? []).map((st) => [st.id, st]));
      paintState.flaggedNodes = new Set(
        (next.state?.rf_mars?.queue_slack ?? [])
          .filter((entry) => entry.slack_s < 0 && entry.bay_id)
          .map((entry) => entry.bay_id as string),
      );

      // Mirror into the painter snapshot right away (no React commit needed).
      const paintSnapshot = renderStateRef.current;
      paintSnapshot.frame = next;
      paintSnapshot.motionModel = model;
      paintSnapshot.stations = paintState.stations;
      paintSnapshot.flaggedNodes = paintState.flaggedNodes;
      paintSnapshot.lifecycle = next.lifecycle ?? paintSnapshot.lifecycle;

      // HUD counters are the only React state a live keyframe touches, and only at
      // ~5 Hz. Evaluate scene only when pushing HUD or forcing a non-running paint!
      const sessionChanged = !prev || prev.session_id !== next.session_id;
      const shouldPushHud =
        sessionChanged ||
        Boolean(next.snapshot_reset) ||
        next.lifecycle !== 'running' ||
        now - hudPushedAtRef.current >= LIVE_HUD_FLUSH_MS;
      if (shouldPushHud) {
        const evalT = next.lifecycle === 'running' ? clk.displayT : simT;
        const evalNow = evaluateSceneAtTime(model, mapIndexRef.current, evalT, undefined, 1, false);
        const selId = renderStateRef.current.selectedAgvId;
        const selV = selId ? evalNow.vehicles.find((v) => v.id === selId) ?? null : null;
        paintState.activeBays = evalNow.activeBays.size;
        paintState.moving = evalNow.movingCount;
        paintState.carrying = evalNow.carryingCount;
        paintState.nextDispatchS = evalNow.nextDispatchS;
        paintState.selectedVehicle = selV;
        activeBaysRef.current = evalNow.activeBays.size;
        hudPushedAtRef.current = now;
        lastSceneRef.current = evalNow;
        setLiveHud({
          moving: evalNow.movingCount,
          carrying: evalNow.carryingCount,
          activeBays: evalNow.activeBays.size,
          activeWagonCount: evalNow.activeWagonCount,
          nextDispatchS: evalNow.nextDispatchS,
          selectedVehicle: selV,
        });
      }

      // Static screenshots, Playwright probes and every non-live source get an
      // immediate synchronous paint. While running, the VSync loop owns painting.
      if (force || sessionChanged || Boolean(next.snapshot_reset) || next.lifecycle !== 'running') {
        paintCanvas(now);
      }
    },
    [paintCanvas],
  );

  // Prop path (initial frame, replay, legacy, ~5 Hz React commits).
  useEffect(() => {
    commitFrame(frame);
  }, [frame, commitFrame]);

  // Live path: every raw WS keyframe is committed the instant it lands.
  useEffect(() => {
    if (!onLiveFrame) return;
    return onLiveFrame((live) => commitFrame(live));
  }, [onLiveFrame, commitFrame]);

  // A new map/geometry index rebuilds the motion model from the current keyframe.
  useEffect(() => {
    if (paintStateRef.current.frame) commitFrame(paintStateRef.current.frame, true);
  }, [mapIndex, commitFrame]);

  // Geometry, toggles and selection always paint synchronously: zero blank frames
  // for screenshots, Playwright probes and static (paused/finished) views.
  useEffect(() => {
    paintCanvas(performance.now());
  }, [
    paintCanvas,
    map,
    viewportSize,
    zoom,
    center,
    showHeatmap,
    showRoutes,
    showTrails,
    showZones,
    selectedNodeId,
    selectedAgvId,
    lang,
    lifecycle,
  ]);

  // VSync-aligned animation loop: native monitor refresh (60/120/144 Hz). The old
  // manual `now >= nextPaintAt` throttle rounded every second VSync into the next
  // bucket (halving 60 Hz to 30 FPS), and `liveHud.activeBays` in the dependency
  // list tore the loop down mid-simulation. Neither is needed: active bays are read
  // from the paint ref instead.
  useEffect(() => {
    const shouldAnimate =
      lifecycle === 'running' ||
      activeBaysRef.current > 0 ||
      Boolean(selectedAgvId) ||
      frame?.data_source === 'PHYSICAL_F3_DEFERRED';
    if (!shouldAnimate) return;
    let rafId = 0;
    const tick = (now: number) => {
      if (!document.hidden) paintCanvas(now, true);
      rafId = window.requestAnimationFrame(tick);
    };
    rafId = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(rafId);
  }, [lifecycle, selectedAgvId, frame?.data_source, paintCanvas]);

  const applyZoom = (level: number) => {
    const view = viewRef.current;
    const clamped = Math.max(0.6, Math.min(6, level));
    setZoom(clamped);
    if (clamped === 1) {
      setCenter(null);
      setFollowAgv(false);
    } else if (selectedNode) {
      setCenter([selectedNode.x, selectedNode.y]);
    } else if (view) {
      setCenter([view.cx, view.cy]);
    }
  };

  const panBy = (dx: number, dy: number) => {
    const view = viewRef.current;
    if (!view) return;
    setFollowAgv(false);
    setCenter([view.cx + (dx * 75) / view.scale, view.cy + (dy * 75) / view.scale]);
  };

  const handlePointerDown = (event: React.PointerEvent<HTMLDivElement>) => {
    const view = viewRef.current;
    if (!view || event.button !== 0) return;
    if ((event.target as HTMLElement).closest('button, select, input, .hud-interactive')) return;
    dragRef.current = {
      x: event.clientX,
      y: event.clientY,
      cx: view.cx,
      cy: view.cy,
      scale: view.scale,
      moved: false,
    };
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const handlePointerMove = (event: React.PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag) {
      if ((event.target as HTMLElement).closest('button, select, input, .hud-interactive')) {
        if (hoveringAgv) setHoveringAgv(false);
        return;
      }
      const rect = mapViewRef.current?.getBoundingClientRect();
      if (rect) {
        const px = event.clientX - rect.left;
        const py = event.clientY - rect.top;
        const hits = screenVehiclesRef.current;
        let hit = false;
        for (let i = hits.length - 1; i >= 0; i -= 1) {
          if (Math.hypot(px - hits[i].sx, py - hits[i].sy) <= hits[i].radius + 4) {
            hit = true;
            break;
          }
        }
        if (hit !== hoveringAgv) setHoveringAgv(hit);
      }
      return;
    }
    if (Math.abs(event.clientX - drag.x) > 2 || Math.abs(event.clientY - drag.y) > 2) {
      drag.moved = true;
      if (followAgv) setFollowAgv(false);
    }
    setCenter([
      drag.cx - (event.clientX - drag.x) / drag.scale,
      drag.cy + (event.clientY - drag.y) / drag.scale,
    ]);
  };

  const handlePointerUp = (event: React.PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    dragRef.current = null;
    if (!drag || drag.moved) return;
    if ((event.target as HTMLElement).closest('button, select, input, .hud-interactive')) return;
    const rect = mapViewRef.current?.getBoundingClientRect();
    if (!rect) return;
    const px = event.clientX - rect.left;
    const py = event.clientY - rect.top;
    // Hit-test rendered AGVs (top-most first)
    const hits = screenVehiclesRef.current;
    for (let i = hits.length - 1; i >= 0; i -= 1) {
      const h = hits[i];
      if (Math.hypot(px - h.sx, py - h.sy) <= h.radius + 4) {
        setSelectedAgvId(h.vehicle.id);
        return;
      }
    }
  };

  const handlePointerCancel = () => {
    dragRef.current = null;
  };

  const handleWheel = (event: React.WheelEvent<HTMLDivElement>) => {
    const view = viewRef.current;
    if (!view) return;
    const factor = event.deltaY < 0 ? 1.15 : 1 / 1.15;
    applyZoom(zoom * factor);
  };

  const nodeDetailText = useMemo(() => {
    if (!selectedNode) return t.selectNodePrompt;
    const st = stations.get(selectedNode.id);
    const count = (frame?.agvs ?? []).filter((v) => v.node === selectedNode.id).length;
    const queue = st?.queue ?? [];
    return (
      `${selectedNode.id} · ${selectedNode.kind} · (${selectedNode.x}, ${selectedNode.y}) m · ${count} ${t.agvsAtNode}` +
      (st ? ` · ${queue.length} ${t.queuedUnit}${queue.length ? ` (${queue.join(', ')})` : ''}` : '')
    );
  }, [selectedNode, stations, frame?.agvs, t]);

  const totalVehicles = frame?.state?.observation?.evidence
    ? 1
    : (frame?.agvs?.length ?? 0);

  const metaSummary = map?.nodes.length
    ? `${map.scenario_id ?? 'legacy'} · ${map.nodes.length} ${t.nodesUnit} · ${Math.round(worldMetrics.worldWidth)} × ${Math.round(worldMetrics.worldHeight)} m · ${totalVehicles} ${t.vehiclesUnit}`
    : '';

  const selV = liveHud.selectedVehicle;
  // Freshest evaluated bay of the inspected station (every concurrent wagon listed).
  const selectedBay = selectedNodeId
    ? (lastSceneRef.current?.activeBays.get(selectedNodeId) ?? null)
    : null;
  const canCanvasTogglePlay =
    !busy &&
    (lifecycle === 'running' || (lifecycle === 'paused' && connection === 'connected'));

  return (
    <section
      id="fleet"
      aria-labelledby="fleet-title"
      className="relative flex-1 min-w-0 min-h-0 flex flex-col overflow-hidden bg-[#f1f5f9] border-x border-slate-200"
    >
      <h2 id="fleet-title" className="sr-only">
        {t.fleetMapTitle}
      </h2>

      {/* Full-bleed 60fps Digital-Twin Viewport */}
      <div
        id="fleet-map"
        ref={mapViewRef}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onLostPointerCapture={handlePointerCancel}
        onWheel={handleWheel}
        className={`relative flex-1 w-full h-full overflow-hidden touch-none select-none ${
          hoveringAgv ? 'cursor-pointer' : 'cursor-grab active:cursor-grabbing'
        }`}
      >
        <canvas
          ref={canvasRef}
          aria-label="Fleet positions, station queues and layout geometry"
          className="absolute inset-0 w-full h-full block"
        />

        {/* Crisp Non-Overlapping Glass Labels */}
        <div className="absolute inset-0 pointer-events-none" aria-hidden="true">
          {placed.map((item) => (
            <span
              key={item.node.id}
              className="map-label"
              data-node-id={item.node.id}
              data-important={String(item.important)}
              hidden={!item.labelVisible}
              style={{ left: `${item.labelLeft}px`, top: `${item.labelTop}px` }}
            >
              {item.node.id}
            </span>
          ))}
        </div>

        {/* Interactive Node Hit Targets */}
        <div className="absolute inset-0 pointer-events-none">
          {placed.map((item) => (
            <button
              key={item.node.id}
              type="button"
              className="node-hit"
              data-node-id={item.node.id}
              data-label-visible={String(item.labelVisible)}
              aria-label={`Inspect ${item.node.id}`}
              aria-pressed={item.node.id === selectedNodeId}
              hidden={!item.inside}
              style={{ left: `${item.x}px`, top: `${item.y}px`, zIndex: ['station', 'service_dock'].includes(item.node.kind) ? 3 : item.important ? 2 : 1 }}
              onClick={() => {
                if (!dragRef.current?.moved) onInspectNode(item.node);
              }}
            />
          ))}
        </div>

        {/* Top Floating Compact HUD Strip (non-occluding interactive toolbar) */}
        <div className="hud-interactive absolute top-2 inset-x-2 z-20 flex flex-wrap items-start justify-between gap-1.5 pointer-events-none">
          <div className="scada-hud rounded-lg px-2 py-1 flex items-center gap-2 pointer-events-none min-w-0 max-w-[44%] xl:max-w-[54%]">
            <div className="min-w-0">
              <p
                id="map-meta"
                className="text-[10.5px] font-mono-num text-sky-900 font-semibold truncate"
              >
                {metaSummary || '—'}
              </p>
              {lifecycle === 'running' && liveHud.moving === 0 && liveHud.activeBays > 0 && (
                <p className="text-[9.5px] font-mono-num text-emerald-700 font-medium truncate">
                  {t.canvasProcessingHint} ({liveHud.activeBays})
                  {liveHud.nextDispatchS != null
                    ? ` · ${t.canvasNextDispatch} ~T=${Math.round(liveHud.nextDispatchS)}s`
                    : ''}
                </p>
              )}
            </div>

            <div className="h-5 w-px bg-slate-200 hidden xl:block shrink-0" />
            <div className="hidden xl:flex items-center gap-2 text-[10px] font-mono-num shrink-0">
              <span className="inline-flex items-center gap-1 text-slate-600">
                {t.canvasMoving}
                <strong className="text-sky-700">{liveHud.moving}</strong>
              </span>
              <span className="inline-flex items-center gap-1 text-slate-600">
                {t.canvasCarrying}
                <strong className="text-violet-700">{liveHud.carrying}</strong>
              </span>
              <span className="inline-flex items-center gap-1 text-slate-600">
                {t.canvasActiveBays}
                <strong className="text-emerald-700">
                  {liveHud.activeWagonCount > liveHud.activeBays
                    ? lang === 'zh'
                      ? `${liveHud.activeBays} 工位 / ${liveHud.activeWagonCount} 车`
                      : `${liveHud.activeBays} bays / ${liveHud.activeWagonCount} wagons`
                    : liveHud.activeBays}
                </strong>
              </span>
              <span className="inline-flex items-center gap-1 text-slate-600">
                {t.queuedNodes}
                <strong className={queuedStationCount > 0 ? 'text-amber-700' : 'text-slate-700'}>
                  {queuedStationCount}
                </strong>
              </span>
            </div>
          </div>

          <div className="scada-hud relative z-30 rounded-lg p-1 flex items-center gap-0.5 pointer-events-auto shrink-0">
            {/* Floating Canvas Play/Pause micro-control (distinct aria-label!) */}
            {(lifecycle === 'running' || lifecycle === 'paused') && (
              <>
                <button
                  id="canvas-play-pause"
                  type="button"
                  aria-label={t.canvasPlayPause}
                  title={t.canvasPlayPause}
                  disabled={!canCanvasTogglePlay}
                  onClick={() => (lifecycle === 'running' ? onPause?.() : onResume?.())}
                  className={`p-1 rounded cursor-pointer transition disabled:opacity-40 ${
                    lifecycle === 'running'
                      ? 'bg-amber-50 text-amber-700 border border-amber-300 hover:bg-amber-100'
                      : 'bg-emerald-50 text-emerald-700 border border-emerald-300 hover:bg-emerald-100'
                  }`}
                >
                  {lifecycle === 'running' ? (
                    <Pause className="w-3.5 h-3.5" />
                  ) : (
                    <Play className="w-3.5 h-3.5 fill-current" />
                  )}
                </button>
                <div className="w-px h-4 bg-slate-200 mx-0.5" />
              </>
            )}

            <button
              id="toggle-heatmap"
              type="button"
              title={t.congestionHeatmap}
              aria-pressed={showHeatmap}
              onClick={() => setShowHeatmap((v) => !v)}
              className={`inline-flex items-center gap-1 px-1.5 py-1 rounded text-[10.5px] font-medium cursor-pointer transition ${
                showHeatmap
                  ? 'bg-amber-50 border border-amber-400 text-amber-800 font-semibold'
                  : 'text-slate-700 hover:bg-sky-50 hover:text-sky-700 border border-transparent'
              }`}
            >
              <Flame className={`w-3 h-3 ${showHeatmap ? 'text-orange-600' : 'text-slate-500'}`} />
              <span className="hidden xl:inline">{t.congestionHeatmap}</span>
            </button>

            <button
              id="toggle-routes"
              type="button"
              title={t.layerRoutes}
              aria-pressed={showRoutes}
              onClick={() => setShowRoutes((v) => !v)}
              className={`inline-flex items-center gap-1 px-1.5 py-1 rounded text-[10.5px] font-medium cursor-pointer transition ${
                showRoutes
                  ? 'bg-sky-50 border border-sky-300 text-sky-800 font-semibold'
                  : 'text-slate-600 hover:bg-sky-50 hover:text-sky-700 border border-transparent'
              }`}
            >
              <Route className="w-3 h-3" />
              <span className="hidden 2xl:inline">{t.layerRoutes}</span>
            </button>

            <button
              id="toggle-trails"
              type="button"
              title={t.layerTrails}
              aria-pressed={showTrails}
              onClick={() => setShowTrails((v) => !v)}
              className={`inline-flex items-center gap-1 px-1.5 py-1 rounded text-[10.5px] font-medium cursor-pointer transition ${
                showTrails
                  ? 'bg-violet-50 border border-violet-300 text-violet-800 font-semibold'
                  : 'text-slate-600 hover:bg-sky-50 hover:text-sky-700 border border-transparent'
              }`}
            >
              <Waves className="w-3 h-3" />
              <span className="hidden 2xl:inline">{t.layerTrails}</span>
            </button>

            <button
              id="toggle-zones"
              type="button"
              title={t.layerZones}
              aria-pressed={showZones}
              onClick={() => setShowZones((v) => !v)}
              className={`inline-flex items-center gap-1 px-1.5 py-1 rounded text-[10.5px] font-medium cursor-pointer transition ${
                showZones
                  ? 'bg-sky-50 border border-sky-300 text-sky-800 font-semibold'
                  : 'text-slate-600 hover:bg-sky-50 hover:text-sky-700 border border-transparent'
              }`}
            >
              <Layers className="w-3 h-3" />
              <span className="hidden 2xl:inline">{t.layerZones}</span>
            </button>

            <div className="w-px h-4 bg-slate-200 mx-0.5" />

            <button
              id="zoom-fit"
              type="button"
              onClick={() => applyZoom(1)}
              className="inline-flex items-center gap-1 px-1.5 py-1 rounded text-[10.5px] font-medium text-slate-700 hover:bg-sky-50 hover:text-sky-700 cursor-pointer transition"
            >
              <Maximize2 className="w-3 h-3" />
              {t.fit}
            </button>
            <button
              id="zoom-detail"
              type="button"
              onClick={() => applyZoom(1.65)}
              className="inline-flex items-center gap-1 px-1.5 py-1 rounded text-[10.5px] font-medium text-slate-700 hover:bg-sky-50 hover:text-sky-700 cursor-pointer transition"
            >
              <ZoomIn className="w-3 h-3" />
              {t.detailZoom}
            </button>

            <div className="w-px h-4 bg-slate-200 mx-0.5" />

            <button
              type="button"
              aria-label="Zoom out"
              onClick={() => applyZoom(zoom / 1.25)}
              className="p-1 rounded text-slate-600 hover:bg-slate-100 hover:text-slate-900 cursor-pointer"
            >
              <Minus className="w-3 h-3" />
            </button>
            <span className="text-[10px] font-mono-num text-slate-700 font-medium min-w-[32px] text-center">
              {Math.round(zoom * 100)}%
            </span>
            <button
              type="button"
              aria-label="Zoom in"
              onClick={() => applyZoom(zoom * 1.25)}
              className="p-1 rounded text-slate-600 hover:bg-slate-100 hover:text-slate-900 cursor-pointer"
            >
              <Plus className="w-3 h-3" />
            </button>

            <div className="w-px h-4 bg-slate-200 mx-0.5 hidden 2xl:block" />
            <div className="hidden 2xl:flex items-center gap-0.5">
              <button
                id="pan-left"
                type="button"
                aria-label={t.panLeft}
                onClick={() => panBy(-1, 0)}
                className="p-1 rounded text-slate-600 hover:bg-slate-100 hover:text-sky-700 cursor-pointer"
              >
                <ArrowLeft className="w-3 h-3" />
              </button>
              <button
                id="pan-up"
                type="button"
                aria-label={t.panUp}
                onClick={() => panBy(0, 1)}
                className="p-1 rounded text-slate-600 hover:bg-slate-100 hover:text-sky-700 cursor-pointer"
              >
                <ArrowUp className="w-3 h-3" />
              </button>
              <button
                id="pan-down"
                type="button"
                aria-label={t.panDown}
                onClick={() => panBy(0, -1)}
                className="p-1 rounded text-slate-600 hover:bg-slate-100 hover:text-sky-700 cursor-pointer"
              >
                <ArrowDown className="w-3 h-3" />
              </button>
              <button
                id="pan-right"
                type="button"
                aria-label={t.panRight}
                onClick={() => panBy(1, 0)}
                className="p-1 rounded text-slate-600 hover:bg-slate-100 hover:text-sky-700 cursor-pointer"
              >
                <ArrowRight className="w-3 h-3" />
              </button>
            </div>
          </div>
        </div>

        {/* Bottom Floating HUDs: Semantic Legend + AGV Inspector + Node Inspector */}
        <div className="hud-interactive absolute bottom-2 inset-x-2 z-10 flex flex-wrap items-end justify-between gap-2 pointer-events-none">
          <div className="scada-hud rounded-lg px-2 py-1 flex flex-wrap items-center gap-2 text-[10px] font-medium text-slate-700 pointer-events-auto">
            <span className="inline-flex items-center gap-1">
              <span className="w-2.5 h-2 rounded-xs bg-slate-600" />
              {t.legendIdle}
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="w-2.5 h-2 rounded-xs bg-sky-600" />
              {t.legendAssigned}
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="w-2.5 h-2 rounded-xs bg-violet-600 border border-white shadow-2xs" />
              {t.legendCarrying}
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="w-2.5 h-2.5 rounded-full border-2 border-emerald-500 bg-emerald-50" />
              {t.legendBusyBay}
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="w-2 h-2 rounded-full bg-amber-500" />
              {t.legendQueue}
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="w-2 h-2 rounded-xs bg-slate-300 border border-slate-500" />
              {t.legendObstacle}
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="w-2 h-2 rounded-xs bg-rose-200 border border-rose-500" />
              {t.legendExclusion}
            </span>
            {showHeatmap && (frame?.corridor_wait_heatmap?.max_waiting_s ?? 0) > 0 && (
              <span className="inline-flex items-center gap-1 pl-1.5 border-l border-slate-200 text-orange-800 font-mono-num">
                <span className="w-4 h-1.5 rounded-full bg-gradient-to-r from-amber-400 via-orange-500 to-rose-600" />
                {t.heatmapMaxWait}: {frame?.corridor_wait_heatmap?.max_waiting_s.toFixed(0)}s
              </span>
            )}
          </div>

          <div className="flex flex-col items-end gap-1.5 pointer-events-auto">
            {/* Selected AGV Live Telemetry Card */}
            {selV && (
              <div
                id="agv-inspector"
                className="scada-hud rounded-lg px-2.5 py-1.5 border-amber-300 bg-white/96 max-w-[330px] flex flex-col gap-1 text-[10.5px]"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 font-mono-num font-bold text-slate-900">
                    <span className="w-2 h-2 rounded-full bg-amber-500" />
                    <span>{selV.id}</span>
                    <span className="px-1 py-0 rounded text-[9px] bg-slate-100 border border-slate-200 text-slate-600 font-semibold">
                      {selV.vehicleClass}
                    </span>
                  </div>
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      onClick={() => {
                        setFollowAgv((f) => !f);
                        setCenter([selV.x, selV.y]);
                        if (zoom < 1.5) setZoom(1.65);
                      }}
                      className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[9.5px] font-semibold border cursor-pointer ${
                        followAgv
                          ? 'bg-amber-50 border-amber-400 text-amber-800'
                          : 'bg-white border-slate-200 text-slate-600 hover:border-sky-400 hover:text-sky-700'
                      }`}
                    >
                      <LocateFixed className="w-2.5 h-2.5" />
                      {followAgv ? t.agvFollowing : t.agvFollow}
                    </button>
                    <button
                      type="button"
                      aria-label={t.agvClear}
                      onClick={() => {
                        setSelectedAgvId(null);
                        setFollowAgv(false);
                      }}
                      className="p-0.5 rounded text-slate-400 hover:text-slate-700 hover:bg-slate-100 cursor-pointer"
                    >
                      <X className="w-3 h-3" />
                    </button>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 font-mono-num text-[10px] text-slate-700">
                  <span className="font-semibold text-sky-800">
                    {t.agvPhaseLabels[selV.phase] ?? selV.phase}
                  </span>
                  {selV.component && (
                    <span className="px-1 rounded bg-violet-50 text-violet-800 border border-violet-200">
                      {t.agvComponentLabels[selV.component] ?? selV.component}
                      {selV.wagonId ? ` · W${selV.wagonId}` : ''}
                    </span>
                  )}
                  <span className="text-slate-500">
                    ({selV.x.toFixed(1)}, {selV.y.toFixed(1)}) m
                  </span>
                </div>
                {selV.origin && selV.destination && (
                  <div className="font-mono-num text-[9.5px] text-slate-600 truncate">
                    {selV.origin} → {selV.destination}
                  </div>
                )}
              </div>
            )}

            {/* Node Inspector */}
            <div className="scada-hud rounded-lg px-2.5 py-1 flex flex-col gap-0.5 max-w-[330px]">
              <div className="flex items-center gap-1.5">
                <Crosshair className="w-3 h-3 text-sky-600 shrink-0" />
                <label
                  htmlFor="node-picker"
                  className="text-[10.5px] font-medium text-slate-600 shrink-0 flex items-center gap-1"
                >
                  <Search className="w-2.5 h-2.5" />
                  {t.inspectNode}
                </label>
                <select
                  id="node-picker"
                  aria-label={t.inspectNode}
                  value={selectedNodeId ?? ''}
                  onChange={(e) => {
                    const found = nodeMap.get(e.target.value);
                    if (found) onInspectNode(found);
                  }}
                  className="scada-input text-[10.5px] font-mono-num px-1.5 py-0.5 flex-1 min-w-[110px]"
                >
                  <option value="">{t.chooseNode}</option>
                  {(map?.nodes ?? []).map((n) => (
                    <option key={n.id} value={n.id}>
                      {n.id}
                    </option>
                  ))}
                </select>
              </div>
              <output
                id="node-details"
                aria-live="polite"
                className="text-[10px] font-mono-num text-slate-700 leading-snug truncate"
              >
                {nodeDetailText}
              </output>
              {selectedBay && selectedBay.activeWagons.length > 0 && (
                <ul className="font-mono-num text-[9.5px] text-slate-700 leading-snug flex flex-col gap-0.5 max-h-24 overflow-auto">
                  {selectedBay.activeWagons.map((wagon, idx) => (
                    <li
                      key={`${wagon.wagonId}-${wagon.stage}-${idx}`}
                      className="flex items-center gap-1"
                    >
                      <span className="px-1 rounded bg-emerald-50 border border-emerald-200 text-emerald-800 font-semibold">
                        {/^w/i.test(wagon.wagonId) ? wagon.wagonId.toUpperCase() : `W${wagon.wagonId}`}
                      </span>
                      <span className="text-slate-600 truncate">{wagon.stage}</span>
                      <span className="text-sky-700 font-semibold">
                        {Math.round(Math.max(0, Math.min(1, wagon.progress)) * 100)}%
                      </span>
                      <span className="text-amber-700">
                        {Math.max(0, Math.round(wagon.remainingS))}s
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
