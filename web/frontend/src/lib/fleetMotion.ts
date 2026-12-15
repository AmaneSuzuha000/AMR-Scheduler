import type {
  AgvState,
  FramePayload,
  Lang,
  MapArea,
  MapData,
  MapEdge,
  MapNode,
  RfMarsCarrier,
  RfMarsTransport,
  StationState,
  XY,
} from './types';

export type VisualAgvPhase =
  | 'IDLE'
  | 'TO_PICKUP'
  | 'LOADING'
  | 'CARRYING'
  | 'UNLOADING'
  | 'RETURNING'
  | 'OBSERVED';

export interface PolylineGeom {
  src: string;
  dst: string;
  points: XY[];
  cumLen: number[];
  totalLen: number;
}

export interface MapGeomIndex {
  nodesById: Map<string, MapNode>;
  edgePolylines: Map<string, PolylineGeom>;
  edgesByResource: Map<string, PolylineGeom[]>;
  edgesByPhysical: Map<string, PolylineGeom[]>;
  allEdgeGeoms: Array<{ edge: MapEdge; geom: PolylineGeom }>;
}

interface MotionSegment {
  kind: 'lane' | 'node';
  start: number;
  end: number;
  resource: string;
  nodeId?: string;
  geom?: PolylineGeom;
  synthetic?: boolean;
}

export interface CarrierTimeline {
  id: string;
  ownerKey: string;
  vehicleClass: string;
  fallbackNode?: string;
  fallbackXy?: XY | null;
  fallbackYaw?: number | null;
  fallbackState: string;
  fallbackTask?: string | null;
  fallbackPath?: string[];
  segments: MotionSegment[];
  transports: RfMarsTransport[];
  activeTransportId?: number | string | null;
  priorAnchor?: { t: number; nodeId?: string; x: number; y: number };
}

export interface ActiveBayWagon {
  wagonId: string;
  stage: string;
  progress: number;
  remainingS: number;
  startS: number;
  endS: number;
}

export interface ActiveBayStatus {
  bayId: string;
  stage: string;
  /** Soonest-finishing wagon on this bay (backward-compatible single-wagon view). */
  wagonId?: string;
  progress: number;
  remainingS: number;
  startS: number;
  endS: number;
  /** Concurrent slot capacity reported by the backend station telemetry, when known. */
  slotCapacity?: number;
  /** Every wagon concurrently processing on this bay, soonest-finishing first. */
  activeWagons: ActiveBayWagon[];
}

/** Optional per-station metadata read from `frame.stations` / `rf_mars.stations`. */
export interface StationMeta {
  stage?: string;
  slotCapacity?: number;
  activeWagons: ActiveBayWagon[];
}

export interface FrameMotionModel {
  simTimeS: number;
  isUnifiedReservations: boolean;
  isObserved: boolean;
  carriers: CarrierTimeline[];
  processIntervals: Array<{
    wagonId: string;
    stage: string;
    bayId: string;
    startS: number;
    endS: number;
  }>;
  stationBusyUntil: Map<string, { stage?: string; busyUntilS: number }>;
  /** Optional concurrent-slot metadata per station id (slot_capacity / active_wagons). */
  stationMeta: Map<string, StationMeta>;
  earliestFutureLaneS: number | null;
}

export interface EvaluatedVehicle {
  id: string;
  ownerKey: string;
  vehicleClass: string;
  x: number;
  y: number;
  yawDeg: number | null;
  phase: VisualAgvPhase;
  moving: boolean;
  nodeId?: string;
  component?: string;
  wagonId?: string;
  origin?: string;
  destination?: string;
  transportId?: string;
  legPhase?: string;
  routeAhead: XY[];
  trailBehind: XY[];
}

export interface EvaluatedScene {
  displayTimeS: number;
  vehicles: EvaluatedVehicle[];
  activeBays: Map<string, ActiveBayStatus>;
  /** Total wagons actively processing across every bay (a bay may host several). */
  activeWagonCount: number;
  movingCount: number;
  carryingCount: number;
  dockingCount: number;
  nextDispatchS: number | null;
}

function makePolyline(src: string, dst: string, rawPoints: XY[]): PolylineGeom {
  const points = rawPoints.length >= 2 ? rawPoints : [rawPoints[0] ?? [0, 0], rawPoints[0] ?? [0, 0]];
  const cumLen = [0];
  let total = 0;
  for (let i = 1; i < points.length; i += 1) {
    total += Math.hypot(points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1]);
    cumLen.push(total);
  }
  return { src, dst, points, cumLen, totalLen: total };
}

function reversePolyline(g: PolylineGeom): PolylineGeom {
  return makePolyline(g.dst, g.src, [...g.points].reverse());
}

function finiteFallbackPoint(points: XY[]): { x: number; y: number } {
  if (Array.isArray(points)) {
    for (const pt of points) {
      if (Array.isArray(pt) && Number.isFinite(pt[0]) && Number.isFinite(pt[1])) {
        return { x: pt[0], y: pt[1] };
      }
    }
  }
  return { x: 0, y: 0 };
}

export function samplePolyline(
  geom: PolylineGeom,
  uRaw: number,
): { x: number; y: number; yawDeg: number | null } {
  const points = geom && Array.isArray(geom.points) ? geom.points : [];
  const cumLen = geom && Array.isArray(geom.cumLen) ? geom.cumLen : [];
  const totalLen = geom ? geom.totalLen : Number.NaN;
  const fallback = finiteFallbackPoint(points);
  if (
    !Number.isFinite(uRaw) ||
    !Number.isFinite(totalLen) ||
    totalLen <= 1e-6 ||
    points.length < 2 ||
    cumLen.length < 2
  ) {
    return { x: fallback.x, y: fallback.y, yawDeg: null };
  }
  const u = Math.max(0, Math.min(1, uRaw));
  const target = u * totalLen;
  let seg = 0;
  while (seg < cumLen.length - 2 && cumLen[seg + 1] < target) {
    seg += 1;
  }
  const d0 = cumLen[seg];
  const d1 = cumLen[seg + 1];
  const frac = Number.isFinite(d0) && Number.isFinite(d1) && d1 > d0 ? (target - d0) / (d1 - d0) : 0;
  const p0 = points[seg];
  const p1 = points[seg + 1];
  if (!Array.isArray(p0) || !Array.isArray(p1)) {
    return { x: fallback.x, y: fallback.y, yawDeg: null };
  }
  const [x0, y0] = p0;
  const [x1, y1] = p1;
  if (
    !Number.isFinite(x0) ||
    !Number.isFinite(y0) ||
    !Number.isFinite(x1) ||
    !Number.isFinite(y1) ||
    !Number.isFinite(frac)
  ) {
    return { x: fallback.x, y: fallback.y, yawDeg: null };
  }
  const dx = x1 - x0;
  const dy = y1 - y0;
  const yawDeg = Math.hypot(dx, dy) > 1e-6 ? (Math.atan2(dy, dx) * 180) / Math.PI : null;
  const x = x0 + dx * frac;
  const y = y0 + dy * frac;
  if (!Number.isFinite(x) || !Number.isFinite(y)) {
    return { x: fallback.x, y: fallback.y, yawDeg: null };
  }
  return {
    x,
    y,
    yawDeg,
  };
}

export function slicePolyline(geom: PolylineGeom, u0Raw: number, u1Raw: number): XY[] {
  if (!Number.isFinite(u0Raw) || !Number.isFinite(u1Raw)) return [];
  const u0 = Math.max(0, Math.min(1, u0Raw));
  const u1 = Math.max(0, Math.min(1, u1Raw));
  if (u1 <= u0 + 1e-4) return [];
  const startPt = samplePolyline(geom, u0);
  const endPt = samplePolyline(geom, u1);
  const out: XY[] = [[startPt.x, startPt.y]];
  const d0 = u0 * geom.totalLen;
  const d1 = u1 * geom.totalLen;
  for (let i = 1; i < geom.points.length - 1; i += 1) {
    if (geom.cumLen[i] > d0 + 1e-4 && geom.cumLen[i] < d1 - 1e-4) {
      out.push(geom.points[i]);
    }
  }
  out.push([endPt.x, endPt.y]);
  return out;
}

export function buildMapGeomIndex(map: MapData | null): MapGeomIndex {
  const nodesById = new Map<string, MapNode>();
  const edgePolylines = new Map<string, PolylineGeom>();
  const edgesByResource = new Map<string, PolylineGeom[]>();
  const edgesByPhysical = new Map<string, PolylineGeom[]>();
  const allEdgeGeoms: Array<{ edge: MapEdge; geom: PolylineGeom }> = [];

  if (!map) {
    return { nodesById, edgePolylines, edgesByResource, edgesByPhysical, allEdgeGeoms };
  }

  for (const node of map.nodes ?? []) {
    nodesById.set(node.id, node);
  }

  for (const edge of map.edges ?? []) {
    const src = edge.src || edge.source || '';
    const dst = edge.dst || edge.target || '';
    const a = nodesById.get(src);
    const b = nodesById.get(dst);
    if (!a || !b) continue;
    const rawPts: XY[] =
      edge.centerline_m && edge.centerline_m.length >= 2
        ? edge.centerline_m
        : edge.centerline && edge.centerline.length >= 2
          ? edge.centerline
          : [
              [a.x, a.y],
              [b.x, b.y],
            ];
    // Orient polyline to match src -> dst if endpoints appear flipped
    const dStartToA = Math.hypot(rawPts[0][0] - a.x, rawPts[0][1] - a.y);
    const dEndToA = Math.hypot(rawPts[rawPts.length - 1][0] - a.x, rawPts[rawPts.length - 1][1] - a.y);
    const orderedPts = dEndToA + 0.5 < dStartToA ? [...rawPts].reverse() : rawPts;
    const geom = makePolyline(src, dst, orderedPts);
    allEdgeGeoms.push({ edge, geom });

    const dirKey = `${src}|${dst}`;
    if (!edgePolylines.has(dirKey)) {
      edgePolylines.set(dirKey, geom);
    }
    if (edge.resource) {
      const list = edgesByResource.get(edge.resource) ?? [];
      list.push(geom);
      edgesByResource.set(edge.resource, list);
    }
    if (edge.physical_path_id) {
      const fullKey = `lane:${edge.physical_path_id}:${src}:${dst}`;
      const listFull = edgesByResource.get(fullKey) ?? [];
      listFull.push(geom);
      edgesByResource.set(fullKey, listFull);

      const physKey = `lane:${edge.physical_path_id}`;
      const listPhys = edgesByPhysical.get(physKey) ?? [];
      listPhys.push(geom);
      edgesByPhysical.set(physKey, listPhys);
    }
  }

  return { nodesById, edgePolylines, edgesByResource, edgesByPhysical, allEdgeGeoms };
}

function normalizeOwnerKey(id: string | number): string {
  const s = String(id);
  if (s.startsWith('rf-agv-')) return s.slice(7);
  return s;
}

function resolveLaneGeometry(
  resource: string,
  index: MapGeomIndex,
  prevNode?: string,
  nextNode?: string,
): PolylineGeom | undefined {
  const chooseDirected = (candidates: PolylineGeom[]): PolylineGeom | undefined => {
    if (!candidates.length) return undefined;
    if (prevNode && nextNode) {
      const exact = candidates.find((g) => g.src === prevNode && g.dst === nextNode);
      if (exact) return exact;
      const rev = candidates.find((g) => g.src === nextNode && g.dst === prevNode);
      if (rev) return reversePolyline(rev);
    }
    if (prevNode) {
      const fromPrev = candidates.find((g) => g.src === prevNode);
      if (fromPrev) return fromPrev;
      const toPrev = candidates.find((g) => g.dst === prevNode);
      if (toPrev) return reversePolyline(toPrev);
    }
    if (nextNode) {
      const toNext = candidates.find((g) => g.dst === nextNode);
      if (toNext) return toNext;
      const fromNext = candidates.find((g) => g.src === nextNode);
      if (fromNext) return reversePolyline(fromNext);
    }
    return candidates[0];
  };

  // 1. Direct match on edge.resource or lane:<physical>:<src>:<dst>
  const direct = index.edgesByResource.get(resource);
  if (direct?.length) {
    return chooseDirected(direct);
  }

  // 2. Match on lane:<physical_path_id>
  const phys = index.edgesByPhysical.get(resource);
  if (phys?.length) {
    return chooseDirected(phys);
  }

  // 3. Parse lane:<A>--<B>[:forward|:reverse] or lane:<prefix>:<src>:<dst>
  if (resource.startsWith('lane:')) {
    const body = resource.slice(5);
    const parts = body.split(':');
    // Case A: lane:<A>--<B>[:forward|:reverse]
    const pairPart = parts[0];
    if (pairPart.includes('--')) {
      const [rawA, rawB] = pairPart.split('--', 2);
      const dirToken = parts[1];
      const src = dirToken === 'reverse' ? rawB : rawA;
      const dst = dirToken === 'reverse' ? rawA : rawB;
      const existing = index.edgePolylines.get(`${src}|${dst}`);
      if (existing) return existing;
      const revExisting = index.edgePolylines.get(`${dst}|${src}`);
      if (revExisting) return reversePolyline(revExisting);
      const na = index.nodesById.get(src);
      const nb = index.nodesById.get(dst);
      if (na && nb) {
        return makePolyline(src, dst, [
          [na.x, na.y],
          [nb.x, nb.y],
        ]);
      }
    }
    // Case B: lane:<physical_path_id>:<src>:<dst>
    if (parts.length >= 3) {
      const src = parts[parts.length - 2];
      const dst = parts[parts.length - 1];
      const existing = index.edgePolylines.get(`${src}|${dst}`);
      if (existing) return existing;
      const revExisting = index.edgePolylines.get(`${dst}|${src}`);
      if (revExisting) return reversePolyline(revExisting);
      const na = index.nodesById.get(src);
      const nb = index.nodesById.get(dst);
      if (na && nb) {
        return makePolyline(src, dst, [
          [na.x, na.y],
          [nb.x, nb.y],
        ]);
      }
    }
    // Case C: strip :forward/:reverse and re-check undirected resource
    if (parts.length === 2 && (parts[1] === 'forward' || parts[1] === 'reverse')) {
      const base = index.edgesByResource.get(`lane:${parts[0]}`);
      if (base?.length) {
        const picked = chooseDirected(base);
        if (picked) return parts[1] === 'reverse' && !prevNode && !nextNode ? reversePolyline(picked) : picked;
      }
    }
  }

  // 4. Fallback via prevNode -> nextNode straight edge if both known
  if (prevNode && nextNode && prevNode !== nextNode) {
    const existing = index.edgePolylines.get(`${prevNode}|${nextNode}`);
    if (existing) return existing;
    const revExisting = index.edgePolylines.get(`${nextNode}|${prevNode}`);
    if (revExisting) return reversePolyline(revExisting);
    const na = index.nodesById.get(prevNode);
    const nb = index.nodesById.get(nextNode);
    if (na && nb) {
      return makePolyline(prevNode, nextNode, [
        [na.x, na.y],
        [nb.x, nb.y],
      ]);
    }
  }

  return undefined;
}

export function buildFrameMotionModel(
  frame: FramePayload | null,
  mapIndex: MapGeomIndex,
  extraLaneAnchors?: Map<string, number>,
): FrameMotionModel | null {
  if (!frame) return null;

  const obs = frame.state?.observation?.evidence;
  if (obs) {
    return {
      simTimeS: frame.sim_time_s ?? 0,
      isUnifiedReservations: false,
      isObserved: true,
      carriers: [
        {
          id: 'F3-OBS',
          ownerKey: 'F3-OBS',
          vehicleClass: 'Observed',
          fallbackXy: [obs.x, obs.y],
          fallbackYaw: null,
          fallbackState: 'OBSERVED',
          segments: [],
          transports: [],
        },
      ],
      processIntervals: [],
      stationBusyUntil: new Map(),
      stationMeta: new Map(),
      earliestFutureLaneS: null,
    };
  }

  const rf = frame.state?.rf_mars;
  const reservations = rf?.reservations;
  const hasReservations = Boolean(reservations && Object.keys(reservations).length > 0);
  const simTimeS = frame.sim_time_s ?? 0;

  // Group raw reservation bookings by carrier ownerKey
  const rawByOwner = new Map<
    string,
    Array<{ kind: 'lane' | 'node'; start: number; end: number; resource: string; nodeId?: string }>
  >();
  // Also capture headway follow_gate:<corridor>:lane:... entry gates so we get exact departure times!
  const followGatesByOwner = new Map<
    string,
    Array<{ start: number; end: number; laneResource: string }>
  >();
  let earliestFutureLaneS: number | null = null;

  if (reservations) {
    for (const [resource, entries] of Object.entries(reservations)) {
      const isLane = resource.startsWith('lane:');
      const isNode = resource.startsWith('node:');
      const laneIdx = resource.startsWith('follow_gate:') ? resource.indexOf('lane:') : -1;
      const isFollowGate = laneIdx > 0;
      if (!isLane && !isNode && !isFollowGate) continue;
      const nodeId = isNode ? resource.slice(5) : undefined;
      const gateLaneRes = isFollowGate ? resource.slice(laneIdx) : undefined;
      for (const entry of entries) {
        if (!Array.isArray(entry) || entry.length < 3) continue;
        const start = Number(entry[0]);
        const end = Number(entry[1]);
        if (!Number.isFinite(start) || !Number.isFinite(end) || end < start) continue;
        const ownerKey = normalizeOwnerKey(entry[2]);
        if (isFollowGate && gateLaneRes) {
          const gList = followGatesByOwner.get(ownerKey) ?? [];
          gList.push({ start, end, laneResource: gateLaneRes });
          followGatesByOwner.set(ownerKey, gList);
          if (start > simTimeS && (earliestFutureLaneS === null || start < earliestFutureLaneS)) {
            earliestFutureLaneS = start;
          }
          continue;
        }
        const list = rawByOwner.get(ownerKey) ?? [];
        list.push({ kind: isLane ? 'lane' : 'node', start, end, resource, nodeId });
        rawByOwner.set(ownerKey, list);
        if (isLane && start > simTimeS && (earliestFutureLaneS === null || start < earliestFutureLaneS)) {
          earliestFutureLaneS = start;
        }
      }
    }
  }

  // Group transports by carrier ownerKey
  const transportsByOwner = new Map<string, RfMarsTransport[]>();
  for (const tr of rf?.transports ?? []) {
    if (tr.agent == null) continue;
    const ownerKey = normalizeOwnerKey(tr.agent);
    const list = transportsByOwner.get(ownerKey) ?? [];
    list.push(tr);
    transportsByOwner.set(ownerKey, list);
  }
  for (const list of transportsByOwner.values()) {
    list.sort((a, b) => (a.assigned_s ?? a.released_s ?? 0) - (b.assigned_s ?? b.released_s ?? 0));
  }

  // Carrier class metadata lookup
  const carrierMeta = new Map<string, RfMarsCarrier>();
  for (const c of rf?.carriers ?? []) {
    carrierMeta.set(c.id, c);
  }

  // Process intervals & station busy states
  const processIntervals: FrameMotionModel['processIntervals'] = [];
  for (const row of rf?.process_intervals ?? []) {
    if (!Array.isArray(row) || row.length < 5) continue;
    const startS = Number(row[3]);
    const endS = Number(row[4]);
    if (!Number.isFinite(startS) || !Number.isFinite(endS)) continue;
    processIntervals.push({
      wagonId: String(row[0]),
      stage: String(row[1]),
      bayId: String(row[2]),
      startS,
      endS,
    });
  }

  const stationBusyUntil = new Map<string, { stage?: string; busyUntilS: number }>();
  const stationMeta = new Map<string, StationMeta>();
  for (const st of [...(rf?.stations ?? []), ...(frame.stations ?? [])]) {
    if (!st || typeof st.id !== 'string') continue;
    if (typeof st.busy_until_s === 'number' && Number.isFinite(st.busy_until_s)) {
      stationBusyUntil.set(st.id, { stage: st.stage, busyUntilS: st.busy_until_s });
    }
    // Optional concurrent-slot telemetry: how many wagons the bay can host at once
    // and which wagons are on it right now (drives the multi-wagon dock rings).
    const prevMeta = stationMeta.get(st.id);
    const slotCapacity = finiteOrNull(st.slot_capacity) ?? prevMeta?.slotCapacity;
    const activeWagons = normalizeStationActiveWagons(st.active_wagons, st.stage);
    stationMeta.set(st.id, {
      stage: st.stage ?? prevMeta?.stage,
      slotCapacity: slotCapacity != null && slotCapacity > 0 ? slotCapacity : prevMeta?.slotCapacity,
      activeWagons: activeWagons.length > 0 ? activeWagons : prevMeta?.activeWagons ?? [],
    });
  }

  // Build per-carrier resolved motion timelines
  const agvList: AgvState[] = frame.agvs ?? [];
  const carriers: CarrierTimeline[] = agvList.map((agv, idx) => {
    const id = agv.id ?? `agv-${idx}`;
    const ownerKey = normalizeOwnerKey(id);
    const meta = carrierMeta.get(id);
    const rawSegs = rawByOwner.get(ownerKey) ?? [];
    rawSegs.sort((a, b) => a.start - b.start || (a.kind === 'node' ? -1 : 1));

    const segments: MotionSegment[] = [];
    for (let i = 0; i < rawSegs.length; i += 1) {
      const seg = rawSegs[i];
      if (seg.kind === 'node') {
        segments.push({ ...seg });
      } else {
        // Look up nearest adjacent node bookings to disambiguate undirected corridor direction
        let prevNode: string | undefined;
        for (let j = i - 1; j >= 0 && j >= i - 3; j -= 1) {
          if (rawSegs[j].kind === 'node' && seg.start - rawSegs[j].end <= 15) {
            prevNode = rawSegs[j].nodeId;
            break;
          }
        }
        let nextNode: string | undefined;
        for (let j = i + 1; j < rawSegs.length && j <= i + 3; j += 1) {
          if (rawSegs[j].kind === 'node' && rawSegs[j].start - seg.end <= 15) {
            nextNode = rawSegs[j].nodeId;
            break;
          }
        }
        // If prevNode wasn't booked as a node, chain from previous lane segment's dst
        if (!prevNode && segments.length > 0) {
          const prev = segments[segments.length - 1];
          if (prev.kind === 'lane' && prev.geom && seg.start - prev.end <= 5) {
            prevNode = prev.geom.dst;
          }
        }
        const geom = resolveLaneGeometry(seg.resource, mapIndex, prevNode, nextNode);
        segments.push({ ...seg, geom });
      }
    }

    // Bridge headway-following corridor gaps between consecutive node bookings
    // (on follow-gate corridors like railway03_slp main_arterial, only the 3s entry gate is locked,
    // while the AGV glides smoothly from nodeA.end to nodeB.start along the authored edge!)
    const nodeSegs = segments.filter((s) => s.kind === 'node' && s.nodeId);
    const extraLanes: MotionSegment[] = [];
    for (let i = 0; i + 1 < nodeSegs.length; i += 1) {
      const nA = nodeSegs[i];
      const nB = nodeSegs[i + 1];
      if (!nA.nodeId || !nB.nodeId || nA.nodeId === nB.nodeId) continue;
      if (nB.start <= nA.end + 0.05 || nB.start - nA.end > 180) continue;
      const hasLaneCover = segments.some(
        (s) => s.kind === 'lane' && s.geom && s.end > nA.end + 0.25 && s.start < nB.start - 0.25,
      );
      if (hasLaneCover) continue;
      const direct = mapIndex.edgePolylines.get(`${nA.nodeId}|${nB.nodeId}`);
      const rev = direct ? undefined : mapIndex.edgePolylines.get(`${nB.nodeId}|${nA.nodeId}`);
      const geom = direct ?? (rev ? reversePolyline(rev) : undefined);
      if (geom) {
        extraLanes.push({
          kind: 'lane',
          start: nA.end,
          end: nB.start,
          resource: `follow:${nA.nodeId}:${nB.nodeId}`,
          geom,
        });
      }
    }

    // Reconstruct currently in-flight headway/pruned lane segment from carrier's live source->target edge
    const hasActiveLaneNow =
      segments.some((s) => s.kind === 'lane' && s.geom && s.start <= simTimeS && simTimeS <= s.end) ||
      extraLanes.some((s) => s.start <= simTimeS && simTimeS <= s.end);
    if (
      !hasActiveLaneNow &&
      meta?.source_node_id &&
      meta?.target_node_id &&
      meta.source_node_id !== meta.target_node_id
    ) {
      const geom =
        (meta.resource
          ? resolveLaneGeometry(meta.resource, mapIndex, meta.source_node_id, meta.target_node_id)
          : undefined) ??
        mapIndex.edgePolylines.get(`${meta.source_node_id}|${meta.target_node_id}`) ??
        (() => {
          const rev = mapIndex.edgePolylines.get(`${meta.target_node_id}|${meta.source_node_id}`);
          return rev ? reversePolyline(rev) : undefined;
        })();
      if (geom) {
        const targetNodeSeg = nodeSegs.find(
          (n) => n.nodeId === meta.target_node_id && n.start >= simTimeS - 1,
        );
        const gates = followGatesByOwner.get(ownerKey) ?? [];
        const matchedGate = meta.resource
          ? gates.find(
              (g) =>
                g.laneResource === meta.resource &&
                g.start <= simTimeS + 1 &&
                (!targetNodeSeg || g.start < targetNodeSeg.start),
            )
          : undefined;
        const estDuration = Math.max(5, Math.min(80, geom.totalLen / 0.9));
        const anchorKey = `${id}|${meta.source_node_id}|${meta.target_node_id}`;
        let tStart: number;
        let tEnd: number;
        if (matchedGate) {
          tStart = matchedGate.start;
          tEnd = targetNodeSeg ? targetNodeSeg.start : tStart + estDuration;
          extraLaneAnchors?.set(anchorKey, tStart);
        } else if (targetNodeSeg) {
          tEnd = targetNodeSeg.start;
          const prevAnchor = extraLaneAnchors?.get(anchorKey);
          tStart =
            prevAnchor != null && prevAnchor < tEnd - 0.1
              ? prevAnchor
              : Math.min(simTimeS - 0.5, tEnd - estDuration);
          extraLaneAnchors?.set(anchorKey, tStart);
        } else {
          const prevAnchor = extraLaneAnchors?.get(anchorKey);
          tStart = prevAnchor != null && simTimeS - prevAnchor <= estDuration * 2 ? prevAnchor : simTimeS - 0.5;
          extraLaneAnchors?.set(anchorKey, tStart);
          tEnd = Math.max(simTimeS + 1.0, tStart + estDuration);
        }
        if (tEnd > tStart + 0.1) {
          extraLanes.push({
            kind: 'lane',
            start: tStart,
            end: tEnd,
            resource: meta.resource ?? `active:${meta.source_node_id}:${meta.target_node_id}`,
            geom,
            synthetic: true,
          });
        }
      }
    }

    if (extraLanes.length > 0) {
      segments.push(...extraLanes);
      segments.sort((a, b) => a.start - b.start || (a.kind === 'node' ? -1 : 1));
    }

    return {
      id,
      ownerKey,
      vehicleClass: meta?.vehicle_class ?? 'AMR',
      fallbackNode: agv.node ?? meta?.node_id,
      fallbackXy: agv.xy ?? meta?.xy ?? null,
      fallbackYaw: agv.yaw ?? null,
      fallbackState: agv.state,
      fallbackTask: agv.task != null ? String(agv.task) : meta?.transport_id != null ? String(meta.transport_id) : null,
      fallbackPath: agv.path,
      segments,
      transports: transportsByOwner.get(ownerKey) ?? [],
      activeTransportId: meta?.transport_id ?? agv.task ?? null,
    };
  });

  return {
    simTimeS,
    isUnifiedReservations: hasReservations,
    isObserved: false,
    carriers,
    processIntervals,
    stationBusyUntil,
    stationMeta,
    earliestFutureLaneS,
  };
}

/**
 * Merge a freshly arrived keyframe's motion model with the previous rolling timeline.
 *
 * The backend prunes reservations with `end <= sim_time_s`, whereas the smooth
 * phase-locked display clock intentionally trails `sim_time_s` by ~1.4 keyframes
 * (~8–16 sim seconds) as a jitter buffer. Retaining authoritative recent segments
 * from `prev` across the buffer window eliminates single-frame teleports, backward
 * snaps, and mid-edge freezes whenever a new keyframe lands.
 */
export function mergeFrameMotionModel(
  prev: FrameMotionModel | null,
  next: FrameMotionModel | null,
  mapIndex: MapGeomIndex,
  retainAfterT: number,
  displayT: number,
): FrameMotionModel | null {
  if (!next) return null;
  if (!prev || !prev.isUnifiedReservations || !next.isUnifiedReservations) return next;
  if (next.simTimeS < prev.simTimeS - 0.5) return next;

  const prevById = new Map<string, CarrierTimeline>();
  for (const c of prev.carriers) {
    prevById.set(c.id, c);
  }

  const prevScene = evaluateSceneAtTime(prev, mapIndex, Math.min(displayT, prev.simTimeS), undefined, 1, false);
  const prevPosById = new Map<string, { nodeId?: string; x: number; y: number }>();
  for (const v of prevScene.vehicles) {
    prevPosById.set(v.id, { nodeId: v.nodeId, x: v.x, y: v.y });
  }

  const mergedCarriers: CarrierTimeline[] = next.carriers.map((nextC) => {
    const prevC = prevById.get(nextC.id);
    if (!prevC) return nextC;

    const nextAuthLanes = nextC.segments.filter((s) => s.kind === 'lane' && !s.synthetic);
    const nextNodes = nextC.segments.filter((s) => s.kind === 'node');

    const keptPrev: MotionSegment[] = [];
    for (const ps of prevC.segments) {
      if (ps.end < retainAfterT) continue;
      if (ps.start >= next.simTimeS - 0.05) continue;
      if (ps.kind === 'lane') {
        const coveredByNext = nextAuthLanes.some((ns) => ns.start < ps.end - 0.15 && ns.end > ps.start + 0.15);
        if (!coveredByNext) keptPrev.push(ps);
      } else if (ps.kind === 'node') {
        const dupNode = nextNodes.some(
          (ns) => ns.nodeId === ps.nodeId && ns.start < ps.end + 0.1 && ns.end > ps.start - 0.1,
        );
        if (!dupNode) keptPrev.push(ps);
      }
    }

    // Drop synthetic heuristic active-edge guesses from `nextC` whenever an authoritative
    // carried-over segment already covers the same time span cleanly.
    const nextKept = nextC.segments.filter((ns) => {
      if (!ns.synthetic) return true;
      return !keptPrev.some((ps) => ps.kind === 'lane' && !ps.synthetic && ps.start < ns.end - 0.15 && ps.end > ns.start + 0.15);
    });

    const combined: MotionSegment[] = [...keptPrev, ...nextKept];
    combined.sort((a, b) => a.start - b.start || (a.kind === 'node' ? -1 : 1));

    // Re-bridge headway-following corridors across prev-node -> next-node boundaries
    // now that `prev`'s recently pruned departure node is retained in `combined`.
    const allNodes = combined.filter((s) => s.kind === 'node' && s.nodeId);
    const bridges: MotionSegment[] = [];
    for (let i = 0; i + 1 < allNodes.length; i += 1) {
      const nA = allNodes[i];
      const nB = allNodes[i + 1];
      if (!nA.nodeId || !nB.nodeId || nA.nodeId === nB.nodeId) continue;
      if (nB.start <= nA.end + 0.05 || nB.start - nA.end > 180) continue;
      const hasCover = combined.some(
        (s) => s.kind === 'lane' && !s.synthetic && s.geom && s.end > nA.end + 0.25 && s.start < nB.start - 0.25,
      );
      if (hasCover) continue;
      const direct = mapIndex.edgePolylines.get(`${nA.nodeId}|${nB.nodeId}`);
      const rev = direct ? undefined : mapIndex.edgePolylines.get(`${nB.nodeId}|${nA.nodeId}`);
      const geom = direct ?? (rev ? reversePolyline(rev) : undefined);
      if (geom) {
        bridges.push({
          kind: 'lane',
          start: nA.end,
          end: nB.start,
          resource: `follow:${nA.nodeId}:${nB.nodeId}`,
          geom,
        });
      }
    }

    let finalSegs = combined;
    if (bridges.length > 0) {
      // Drop synthetic segments now replaced by exact node-to-node bridges.
      finalSegs = combined.filter((s) => {
        if (!s.synthetic) return true;
        return !bridges.some((b) => b.start < s.end - 0.15 && b.end > s.start + 0.15);
      });
      finalSegs.push(...bridges);
      finalSegs.sort((a, b) => a.start - b.start || (a.kind === 'node' ? -1 : 1));
    }

    const prevPos = prevPosById.get(nextC.id);
    const priorAnchor = prevPos
      ? { t: Math.min(displayT, prev.simTimeS), nodeId: prevPos.nodeId, x: prevPos.x, y: prevPos.y }
      : prevC.priorAnchor;

    return {
      ...nextC,
      segments: finalSegs,
      priorAnchor,
    };
  });

  // Also retain recently ended process intervals behind displayT so active bays don't flicker off early
  const piKeys = new Set(next.processIntervals.map((iv) => `${iv.wagonId}|${iv.stage}|${iv.bayId}|${iv.startS}`));
  const mergedProcessIntervals = [...next.processIntervals];
  for (const iv of prev.processIntervals) {
    if (iv.endS >= retainAfterT && !piKeys.has(`${iv.wagonId}|${iv.stage}|${iv.bayId}|${iv.startS}`)) {
      mergedProcessIntervals.push(iv);
    }
  }

  return {
    ...next,
    carriers: mergedCarriers,
    processIntervals: mergedProcessIntervals,
  };
}

function classifyTransportPhase(
  tr: RfMarsTransport | undefined,
  t: number,
  moving: boolean,
  fallbackState: string,
): VisualAgvPhase {
  if (fallbackState === 'OBSERVED') return 'OBSERVED';
  if (!tr) {
    if (moving) return 'TO_PICKUP';
    if (fallbackState === 'CARRYING' || fallbackState === 'LOADED') return 'CARRYING';
    if (fallbackState === 'LOADING') return 'LOADING';
    if (fallbackState === 'UNLOADING') return 'UNLOADING';
    if (fallbackState === 'TO_PICKUP' || fallbackState === 'MOVING') return 'TO_PICKUP';
    return 'IDLE';
  }
  const loadStart = tr.loading_started_s;
  const picked = tr.picked_s;
  const unloadStart = tr.unloading_started_s;
  const delivered = tr.delivered_s;
  const returned = tr.returned_home_s;
  const assigned = tr.departed_s ?? tr.assigned_s ?? tr.released_s;

  if (unloadStart != null && delivered != null && t >= unloadStart && t < delivered) {
    return 'UNLOADING';
  }
  if (picked != null && t >= picked && (unloadStart == null || t < unloadStart) && (delivered == null || t < delivered)) {
    return 'CARRYING';
  }
  if (loadStart != null && picked != null && t >= loadStart && t < picked) {
    return 'LOADING';
  }
  if (delivered != null && t >= delivered && (returned == null || t < returned)) {
    return moving ? 'RETURNING' : 'IDLE';
  }
  if (assigned != null && t >= assigned && (loadStart == null || t < loadStart)) {
    return 'TO_PICKUP';
  }
  if (moving) return 'TO_PICKUP';
  return fallbackState === 'IDLE' ? 'IDLE' : 'TO_PICKUP';
}

function findActiveTransport(carrier: CarrierTimeline, t: number): RfMarsTransport | undefined {
  if (!carrier.transports.length) return undefined;
  // First try exact temporal bracket
  for (let i = carrier.transports.length - 1; i >= 0; i -= 1) {
    const tr = carrier.transports[i];
    const start = tr.assigned_s ?? tr.released_s ?? 0;
    const end = tr.returned_home_s ?? (tr.delivered_s != null ? tr.delivered_s + 240 : Number.POSITIVE_INFINITY);
    if (t >= start - 1 && t <= end + 1) {
      return tr;
    }
  }
  // Fallback to carrier's reported active transport id
  if (carrier.activeTransportId != null) {
    return carrier.transports.find((tr) => String(tr.id) === String(carrier.activeTransportId));
  }
  return undefined;
}

function finiteOrNull(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

/**
 * Normalize the optional `active_wagons` station telemetry into bay wagon entries.
 * Accepts plain wagon ids as well as rich per-wagon records, so the dock overlay
 * keeps working whichever shape the runtime emits.
 */
function normalizeStationActiveWagons(
  raw: StationState['active_wagons'],
  stage?: string,
): ActiveBayWagon[] {
  if (!raw || raw.length === 0) return [];
  const out: ActiveBayWagon[] = [];
  for (const entry of raw) {
    if (entry == null) continue;
    if (typeof entry === 'string' || typeof entry === 'number') {
      const wagonId = String(entry).trim();
      if (!wagonId) continue;
      out.push({ wagonId, stage: stage ?? 'station', progress: 0, remainingS: 0, startS: 0, endS: 0 });
      continue;
    }
    if (typeof entry !== 'object') continue;
    const rec = entry as unknown as Record<string, unknown>;
    const rawId = rec.wagon_id ?? rec.wagonId ?? rec.id ?? rec.wagon;
    if (rawId == null) continue;
    const wagonId = String(rawId).trim();
    if (!wagonId) continue;
    const rawStage = rec.stage;
    out.push({
      wagonId,
      stage: typeof rawStage === 'string' && rawStage.length > 0 ? rawStage : (stage ?? 'station'),
      progress: Math.max(0, Math.min(1, finiteOrNull(rec.progress) ?? 0)),
      remainingS: Math.max(0, finiteOrNull(rec.remaining_s) ?? finiteOrNull(rec.remainingS) ?? 0),
      startS: finiteOrNull(rec.start_s) ?? finiteOrNull(rec.startS) ?? 0,
      endS: finiteOrNull(rec.end_s) ?? finiteOrNull(rec.endS) ?? 0,
    });
  }
  return out;
}

/** Soonest-finishing first, ties broken lexicographically by wagon id. */
function sortBayWagons(list: ActiveBayWagon[]): ActiveBayWagon[] {
  list.sort((a, b) => a.remainingS - b.remainingS || a.wagonId.localeCompare(b.wagonId));
  return list;
}

export function evaluateSceneAtTime(
  model: FrameMotionModel | null,
  mapIndex: MapGeomIndex,
  t: number,
  legacyPrevXy?: Map<string, XY>,
  legacyAlpha = 1,
  includeTrails = false,
): EvaluatedScene {
  const activeBays = new Map<string, ActiveBayStatus>();
  if (!model) {
    return {
      displayTimeS: t,
      vehicles: [],
      activeBays,
      activeWagonCount: 0,
      movingCount: 0,
      carryingCount: 0,
      dockingCount: 0,
      nextDispatchS: null,
    };
  }

  // 1. Live active workstations from process_intervals + station busy_until_s.
  //    A bay may host several wagons at once (concurrent process slots), so collect
  //    EVERY overlapping interval per bay instead of letting the last one overwrite
  //    the bay: the soonest-finishing wagon feeds the backward-compatible top level.
  let earliestDisassemblyEnd: number | null = null;
  const wagonsByBay = new Map<string, ActiveBayWagon[]>();
  const seenWagonSlots = new Map<string, Set<string>>();
  for (const iv of model.processIntervals) {
    if (!(iv.startS <= t && t < iv.endS)) continue;
    const span = Math.max(1, iv.endS - iv.startS);
    let seen = seenWagonSlots.get(iv.bayId);
    if (!seen) {
      seen = new Set<string>();
      seenWagonSlots.set(iv.bayId, seen);
    }
    const slotKey = `${iv.wagonId}|${iv.stage}|${iv.startS}`;
    if (!seen.has(slotKey)) {
      seen.add(slotKey);
      let list = wagonsByBay.get(iv.bayId);
      if (!list) {
        list = [];
        wagonsByBay.set(iv.bayId, list);
      }
      list.push({
        wagonId: iv.wagonId,
        stage: iv.stage,
        progress: Math.max(0, Math.min(1, (t - iv.startS) / span)),
        remainingS: Math.max(0, iv.endS - t),
        startS: iv.startS,
        endS: iv.endS,
      });
    }
    if (iv.stage === 'disassembly' && (earliestDisassemblyEnd === null || iv.endS < earliestDisassemblyEnd)) {
      earliestDisassemblyEnd = iv.endS;
    }
  }

  for (const [bayId, list] of wagonsByBay) {
    const meta = model.stationMeta.get(bayId);
    if (meta && meta.activeWagons.length > 0) {
      // Backend slot telemetry can still know staggered wagons whose reservation
      // interval already rotated out of the pruned keyframe: keep them visible.
      for (const metaWagon of meta.activeWagons) {
        if (!(metaWagon.startS <= t && t < metaWagon.endS)) continue;
        if (list.some((w) => w.wagonId === metaWagon.wagonId)) continue;
        const span = Math.max(1, metaWagon.endS - metaWagon.startS);
        list.push({
          wagonId: metaWagon.wagonId,
          stage: metaWagon.stage,
          progress: Math.max(0, Math.min(1, (t - metaWagon.startS) / span)),
          remainingS: Math.max(0, metaWagon.endS - t),
          startS: metaWagon.startS,
          endS: metaWagon.endS,
        });
      }
    }
    const sorted = sortBayWagons(list);
    const soonest = sorted[0];
    activeBays.set(bayId, {
      bayId,
      stage: soonest.stage,
      wagonId: soonest.wagonId,
      progress: soonest.progress,
      remainingS: soonest.remainingS,
      startS: soonest.startS,
      endS: soonest.endS,
      slotCapacity: meta?.slotCapacity,
      activeWagons: sorted,
    });
  }

  for (const [bayId, st] of model.stationBusyUntil.entries()) {
    if (activeBays.has(bayId) || !(st.busyUntilS > t)) continue;
    const rem = st.busyUntilS - t;
    const stage = st.stage ?? 'station';
    const startS = Math.max(0, t - 60);
    const endS = st.busyUntilS;
    const meta = model.stationMeta.get(bayId);
    const wagons: ActiveBayWagon[] = [];
    for (const metaWagon of meta?.activeWagons ?? []) {
      const span = metaWagon.endS - metaWagon.startS;
      const bracketed = span > 1e-6 && metaWagon.startS <= t && t < metaWagon.endS;
      const progress = bracketed
        ? Math.max(0, Math.min(1, (t - metaWagon.startS) / span))
        : Math.max(0.05, Math.min(0.95, metaWagon.progress > 0 ? metaWagon.progress : 0.05));
      const remainingS = bracketed
        ? Math.max(0, metaWagon.endS - t)
        : metaWagon.remainingS > 0
          ? metaWagon.remainingS
          : rem;
      wagons.push({
        wagonId: metaWagon.wagonId,
        stage: metaWagon.stage || stage,
        progress,
        remainingS,
        startS: bracketed ? metaWagon.startS : startS,
        endS: bracketed ? metaWagon.endS : endS,
      });
    }
    const sorted = sortBayWagons(wagons);
    const soonest = sorted[0];
    activeBays.set(bayId, {
      bayId,
      stage: soonest?.stage ?? stage,
      wagonId: soonest?.wagonId,
      progress: soonest?.progress ?? Math.max(0.08, Math.min(0.95, 1 - rem / Math.max(rem + 120, 600))),
      remainingS: soonest?.remainingS ?? rem,
      startS: soonest?.startS ?? startS,
      endS: soonest?.endS ?? endS,
      slotCapacity: meta?.slotCapacity,
      activeWagons: sorted,
    });
  }

  let activeWagonCount = 0;
  for (const bay of activeBays.values()) {
    activeWagonCount += Math.max(1, bay.activeWagons.length);
  }

  // 2. Evaluate every vehicle
  const vehicles: EvaluatedVehicle[] = [];
  let movingCount = 0;
  let carryingCount = 0;
  let dockingCount = 0;

  for (const carrier of model.carriers) {
    let x: number | null = null;
    let y: number | null = null;
    let yawDeg: number | null = carrier.fallbackYaw ?? null;
    let moving = false;
    let nodeId = carrier.fallbackNode;
    const routeAhead: XY[] = [];
    const trailBehind: XY[] = [];

    if (model.isUnifiedReservations && carrier.segments.length > 0) {
      const segs = carrier.segments;
      // Find active lane segment first (preferred over touching node boundary)
      let activeIdx = -1;
      for (let i = 0; i < segs.length; i += 1) {
        const s = segs[i];
        if (s.kind === 'lane' && s.geom && t >= s.start && t <= s.end) {
          activeIdx = i;
          break;
        }
      }

      if (activeIdx !== -1) {
        const s = segs[activeIdx];
        const geom = s.geom!;
        const span = Math.max(0.001, s.end - s.start);
        const u = Math.max(0, Math.min(1, (t - s.start) / span));
        const sampled = samplePolyline(geom, u);
        x = sampled.x;
        y = sampled.y;
        yawDeg = sampled.yawDeg;
        moving = true;
        nodeId = u < 0.5 ? geom.src : geom.dst;

        // Collect upcoming reserved route ahead (same continuous travel leg)
        routeAhead.push(...slicePolyline(geom, u, 1));
        let lastEnd = s.end;
        let hops = 0;
        for (let j = activeIdx + 1; j < segs.length && hops < 18; j += 1) {
          const nxt = segs[j];
          if (nxt.start - lastEnd > 22) break; // stop at loading/unloading/parking dwell
          if (nxt.kind === 'lane' && nxt.geom) {
            for (const pt of nxt.geom.points) {
              const prevPt = routeAhead[routeAhead.length - 1];
              if (!prevPt || Math.hypot(prevPt[0] - pt[0], prevPt[1] - pt[1]) > 0.05) {
                routeAhead.push(pt);
              }
            }
            lastEnd = nxt.end;
            hops += 1;
          } else if (nxt.kind === 'node') {
            if (nxt.end - nxt.start > 18) break;
            lastEnd = nxt.end;
          }
        }

        // Collect short fading trail behind (~14s sim window along traversed polylines)
        // ONLY when motion trails are explicitly enabled.
        if (includeTrails) {
          const trailStartT = t - 14;
          const chunks: XY[][] = [];
          const curU0 = Math.max(0, (trailStartT - s.start) / span);
          const curTrail = slicePolyline(geom, curU0, u);
          if (curTrail.length >= 2) chunks.push(curTrail);
          let earliestSegStart = s.start;
          for (let j = activeIdx - 1; j >= 0 && earliestSegStart > trailStartT; j -= 1) {
            const prev = segs[j];
            if (earliestSegStart - prev.end > 8) break;
            if (prev.kind === 'lane' && prev.geom) {
              const pSpan = Math.max(0.001, prev.end - prev.start);
              const pu0 = Math.max(0, (trailStartT - prev.start) / pSpan);
              const segTrail = slicePolyline(prev.geom, pu0, 1);
              if (segTrail.length >= 2) chunks.unshift(segTrail);
            }
            earliestSegStart = prev.start;
          }
          for (const ch of chunks) {
            for (const pt of ch) {
              const last = trailBehind[trailBehind.length - 1];
              if (!last || Math.hypot(last[0] - pt[0], last[1] - pt[1]) > 0.05) {
                trailBehind.push(pt);
              }
            }
          }
        }
      } else {
        // Not currently on a lane: check active node booking or most recently finished segment <= t
        let latestEnded: MotionSegment | undefined;
        let activeNode: MotionSegment | undefined;
        let nextLane: MotionSegment | undefined;
        for (let i = 0; i < segs.length; i += 1) {
          const s = segs[i];
          if (s.kind === 'node' && t >= s.start && t <= s.end) {
            activeNode = s;
          }
          if (s.end <= t) {
            latestEnded = s;
          } else if (!nextLane && s.kind === 'lane' && s.geom && s.start - t <= 45) {
            nextLane = s;
          }
        }
        const endedNodeId = latestEnded?.kind === 'lane' ? latestEnded.geom?.dst : latestEnded?.nodeId;
        const nextSrcId = nextLane?.geom?.src;

        // If a short edge started and finished strictly inside one backend tick gap
        // between `latestEnded` and `nextLane`, bridge cleanly along the map edge (or
        // linearly between endpoints) instead of teleporting across the gap.
        if (
          !activeNode &&
          latestEnded &&
          nextLane?.geom &&
          endedNodeId &&
          nextSrcId &&
          endedNodeId !== nextSrcId &&
          t > latestEnded.end &&
          t < nextLane.start &&
          nextLane.start - latestEnded.end <= 45
        ) {
          const direct = mapIndex.edgePolylines.get(`${endedNodeId}|${nextSrcId}`);
          const rev = direct ? undefined : mapIndex.edgePolylines.get(`${nextSrcId}|${endedNodeId}`);
          const na = mapIndex.nodesById.get(endedNodeId);
          const nb = mapIndex.nodesById.get(nextSrcId);
          const bridgeGeom =
            direct ??
            (rev ? reversePolyline(rev) : na && nb ? makePolyline(endedNodeId, nextSrcId, [[na.x, na.y], [nb.x, nb.y]]) : undefined);
          if (bridgeGeom) {
            const u = Math.max(0, Math.min(1, (t - latestEnded.end) / Math.max(0.001, nextLane.start - latestEnded.end)));
            const sampled = samplePolyline(bridgeGeom, u);
            x = sampled.x;
            y = sampled.y;
            yawDeg = sampled.yawDeg;
            moving = true;
            nodeId = u < 0.5 ? endedNodeId : nextSrcId;
          }
        } else if (
          !activeNode &&
          !latestEnded &&
          nextLane?.geom &&
          carrier.priorAnchor &&
          t >= carrier.priorAnchor.t &&
          t < nextLane.start &&
          nextLane.start - carrier.priorAnchor.t <= 45
        ) {
          const anchor = carrier.priorAnchor;
          const nextPt = samplePolyline(nextLane.geom, 0);
          const distGap = Math.hypot(nextPt.x - anchor.x, nextPt.y - anchor.y);
          if (distGap > 0.2) {
            const direct = anchor.nodeId && nextSrcId ? mapIndex.edgePolylines.get(`${anchor.nodeId}|${nextSrcId}`) : undefined;
            const rev = !direct && anchor.nodeId && nextSrcId ? mapIndex.edgePolylines.get(`${nextSrcId}|${anchor.nodeId}`) : undefined;
            const bridgeGeom =
              direct ??
              (rev ? reversePolyline(rev) : makePolyline(anchor.nodeId ?? 'prev', nextSrcId ?? 'next', [[anchor.x, anchor.y], [nextPt.x, nextPt.y]]));
            const u = Math.max(0, Math.min(1, (t - anchor.t) / Math.max(0.001, nextLane.start - anchor.t)));
            const sampled = samplePolyline(bridgeGeom, u);
            x = sampled.x;
            y = sampled.y;
            yawDeg = sampled.yawDeg;
            moving = true;
            nodeId = u < 0.5 ? anchor.nodeId : nextSrcId;
          }
        }

        if (x === null || y === null) {
          const resolvedNodeId =
            activeNode?.nodeId ??
            endedNodeId ??
            nextSrcId ??
            carrier.fallbackNode;
          if (resolvedNodeId) {
            const nd = mapIndex.nodesById.get(resolvedNodeId);
            if (nd) {
              x = nd.x;
              y = nd.y;
              nodeId = resolvedNodeId;
            }
          }
          // Keep last heading rather than snapping to 0 deg during short junction pauses
          if (latestEnded?.kind === 'lane' && latestEnded.geom) {
            yawDeg = samplePolyline(latestEnded.geom, 1).yawDeg;
          } else if (nextLane?.geom) {
            yawDeg = samplePolyline(nextLane.geom, 0).yawDeg;
          }
        }
      }
    }

    // Fallback to frame's explicit xy (legacy continuous motion or idle staging coordinate)
    if (x === null || y === null) {
      const fbNode = carrier.fallbackNode ? mapIndex.nodesById.get(carrier.fallbackNode) : undefined;
      const xy = carrier.fallbackXy ?? (fbNode ? [fbNode.x, fbNode.y] : null);
      if (!xy || !Number.isFinite(xy[0]) || !Number.isFinite(xy[1])) continue;
      if (legacyPrevXy && legacyAlpha < 1) {
        const prev = legacyPrevXy.get(carrier.id);
        if (prev) {
          x = prev[0] + (xy[0] - prev[0]) * legacyAlpha;
          y = prev[1] + (xy[1] - prev[1]) * legacyAlpha;
          const dx = xy[0] - prev[0];
          const dy = xy[1] - prev[1];
          if (Math.hypot(dx, dy) > 0.05) {
            moving = true;
            if (yawDeg == null) yawDeg = (Math.atan2(dy, dx) * 180) / Math.PI;
          }
        } else {
          [x, y] = xy;
        }
      } else {
        [x, y] = xy;
      }
      // Legacy route preview via agv.path
      if (carrier.fallbackPath && carrier.fallbackPath.length > 0) {
        routeAhead.push([x, y]);
        for (const pid of carrier.fallbackPath.slice(0, 12)) {
          const pn = mapIndex.nodesById.get(pid);
          if (pn) routeAhead.push([pn.x, pn.y]);
        }
      }
    }

    const activeTr = findActiveTransport(carrier, t);
    const phase = classifyTransportPhase(activeTr, t, moving, carrier.fallbackState);
    if (moving) movingCount += 1;
    if (phase === 'CARRYING') carryingCount += 1;
    if (phase === 'LOADING' || phase === 'UNLOADING') dockingCount += 1;

    vehicles.push({
      id: carrier.id,
      ownerKey: carrier.ownerKey,
      vehicleClass: carrier.vehicleClass,
      x,
      y,
      yawDeg,
      phase,
      moving,
      nodeId,
      component: activeTr?.component,
      wagonId: activeTr?.wagon != null ? String(activeTr.wagon) : undefined,
      origin: activeTr?.origin,
      destination: activeTr?.destination,
      transportId: activeTr?.id != null ? String(activeTr.id) : carrier.fallbackTask ?? undefined,
      legPhase: activeTr?.phase,
      routeAhead,
      trailBehind,
    });
  }

  let nextDispatchS: number | null = null;
  if (movingCount === 0) {
    if (model.earliestFutureLaneS != null && model.earliestFutureLaneS > t) {
      nextDispatchS = model.earliestFutureLaneS;
    } else if (earliestDisassemblyEnd != null && earliestDisassemblyEnd > t) {
      nextDispatchS = earliestDisassemblyEnd;
    }
  }

  return {
    displayTimeS: t,
    vehicles,
    activeBays,
    activeWagonCount,
    movingCount,
    carryingCount,
    dockingCount,
    nextDispatchS,
  };
}

export function formatAreaWatermark(area: MapArea, lang: Lang): string | null {
  if (area.label && area.label.trim()) return area.label.trim();
  const id = (area.id ?? '').trim();
  if (!id) return null;
  const zhDict: Record<string, string> = {
    MAIN_AISLE_N: '北侧主通道',
    MAIN_AISLE_S: '南侧主通道',
    ZONE_BODY: '拆解 / 总装主线区',
    ZONE_BOGIE: '转向架检修区',
    ZONE_WHEELSET: '轮对检修区',
    ZONE_COUPLER: '车钩检修区',
    ZONE_BRAKE: '制动阀检修区',
    ZONE_ASSEMBLY: '总装落成区',
    ZONE_STAGING: 'AGV 停泊区',
    rail_corridor_exclusion: '股道禁行区',
    pedestrian_walkway_exclusion: '人行通道',
    crane_swing_exclusion: '行车回转区',
    equipment_mainline_jacking_stands: '主线架车台',
    equipment_bogie_fixture: '转向架台位',
    equipment_wheelset_press: '轮对压装机',
  };
  const enDict: Record<string, string> = {
    MAIN_AISLE_N: 'NORTH ARTERIAL',
    MAIN_AISLE_S: 'SOUTH ARTERIAL',
    ZONE_BODY: 'DISASSEMBLY & BODY',
    ZONE_BOGIE: 'BOGIE OVERHAUL',
    ZONE_WHEELSET: 'WHEELSET LINE',
    ZONE_COUPLER: 'COUPLER BAY',
    ZONE_BRAKE: 'BRAKE VALVE BAY',
    ZONE_ASSEMBLY: 'FINAL ASSEMBLY',
    ZONE_STAGING: 'AGV STAGING',
    rail_corridor_exclusion: 'RAIL EXCLUSION',
    pedestrian_walkway_exclusion: 'WALKWAY',
    crane_swing_exclusion: 'CRANE SWING',
    equipment_mainline_jacking_stands: 'JACKING STANDS',
    equipment_bogie_fixture: 'BOGIE FIXTURE',
    equipment_wheelset_press: 'WHEELSET PRESS',
  };
  if (lang === 'zh' && zhDict[id]) return zhDict[id];
  if (lang === 'en' && enDict[id]) return enDict[id];
  return id.replace(/^ZONE_|^equipment_|_exclusion$/g, '').replace(/_/g, ' ').toUpperCase();
}
