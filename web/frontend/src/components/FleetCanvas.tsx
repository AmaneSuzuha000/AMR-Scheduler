import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  Crosshair,
  Flame,
  Maximize2,
  Minus,
  Plus,
  Search,
  ZoomIn,
} from 'lucide-react';
import type { Dictionary } from '../lib/i18n';
import type { AgvState, FramePayload, MapData, MapNode, StationState } from '../lib/types';

interface FleetCanvasProps {
  t: Dictionary;
  map: MapData | null;
  frame: FramePayload | null;
  selectedNodeId: string | null;
  onInspectNode: (node: MapNode) => void;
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
  const t = Math.max(0, Math.min(1, intensity));
  let r: number;
  let g: number;
  let b: number;
  if (t <= 0.5) {
    const k = t * 2;
    // amber (#f59e0b) -> orange (#f97316)
    r = Math.round(245 + (249 - 245) * k);
    g = Math.round(158 + (115 - 158) * k);
    b = Math.round(11 + (22 - 11) * k);
  } else {
    const k = (t - 0.5) * 2;
    // orange (#f97316) -> crimson red (#e11d48)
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

export function FleetCanvas({
  t,
  map,
  frame,
  selectedNodeId,
  onInspectNode,
}: FleetCanvasProps) {
  const mapViewRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const labelDimsRef = useRef<Map<string, { w: number; h: number }>>(new Map());
  const viewRef = useRef<ViewTransform | null>(null);
  const dragRef = useRef<{
    x: number;
    y: number;
    cx: number;
    cy: number;
    scale: number;
    moved: boolean;
  } | null>(null);

  const [zoom, setZoom] = useState(1);
  const [center, setCenter] = useState<[number, number] | null>(null);
  const [viewportSize, setViewportSize] = useState({ width: 0, height: 0 });
  const [placed, setPlaced] = useState<PlacedNode[]>([]);
  const [showHeatmap, setShowHeatmap] = useState(false);

  useEffect(() => {
    setZoom(1);
    setCenter(null);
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

  const nodeMap = useMemo(() => {
    return new Map((map?.nodes ?? []).map((n) => [n.id, n]));
  }, [map]);

  const stations = useMemo(() => {
    return new Map<string, StationState>(
      (frame?.stations ?? []).map((st) => [st.id, st]),
    );
  }, [frame]);

  const flaggedNodes = useMemo(() => {
    return new Set(
      (frame?.state?.rf_mars?.queue_slack ?? [])
        .filter((e) => e.slack_s < 0 && e.bay_id)
        .map((e) => e.bay_id as string),
    );
  }, [frame]);

  const vehicles: AgvState[] = useMemo(() => {
    const obs = frame?.state?.observation?.evidence;
    if (obs) {
      return [{ id: 'F3-OBS', xy: [obs.x, obs.y], state: 'OBSERVED' }];
    }
    return frame?.agvs ?? [];
  }, [frame]);

  const activeVehicleCount = useMemo(
    () => vehicles.filter((v) => v.state !== 'IDLE').length,
    [vehicles],
  );

  const queuedStationCount = useMemo(() => {
    let n = 0;
    stations.forEach((st) => {
      if (st.queue.length > 0) n += 1;
    });
    return n;
  }, [stations]);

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

  const drawScene = useCallback(() => {
    const mapView = mapViewRef.current;
    const canvas = canvasRef.current;
    if (!mapView || !canvas || !map?.nodes.length) {
      setPlaced([]);
      return;
    }

    const width = viewportSize.width || mapView.clientWidth;
    const height = viewportSize.height || mapView.clientHeight;
    if (!width || !height) return;

    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const dpr = window.devicePixelRatio || 1;
    const pixelWidth = Math.round(width * dpr);
    const pixelHeight = Math.round(height * dpr);
    if (canvas.width !== pixelWidth) canvas.width = pixelWidth;
    if (canvas.height !== pixelHeight) canvas.height = pixelHeight;
    ctx.setTransform(pixelWidth / width, 0, 0, pixelHeight / height, 0, 0);

    // 1. Clean Light Architectural Drafting Canvas Backdrop
    const bgGrad = ctx.createLinearGradient(0, 0, 0, height);
    bgGrad.addColorStop(0, '#f4f7fb');
    bgGrad.addColorStop(1, '#edf2f8');
    ctx.fillStyle = bgGrad;
    ctx.fillRect(0, 0, width, height);

    const { x0, y0, worldWidth, worldHeight } = worldMetrics;
    const padLeft = 36;
    const padRight = 36;
    const padTop = 74;
    const padBottom = 92;
    const availW = Math.max(40, width - padLeft - padRight);
    const availH = Math.max(40, height - padTop - padBottom);
    const scale = Math.min(availW / (worldWidth || 1), availH / (worldHeight || 1)) * zoom;
    const [cx, cy] = center ?? [x0 + worldWidth / 2, y0 + worldHeight / 2];
    viewRef.current = { scale, cx, cy, x0, y0, worldWidth, worldHeight };

    const centerX = padLeft + availW / 2;
    const centerY = padTop + availH / 2;
    const screen = (wx: number, wy: number): [number, number] => [
      centerX + (wx - cx) * scale,
      centerY - (wy - cy) * scale,
    ];

    const [floorLeft, floorBottom] = screen(x0, y0);
    const floorW = worldWidth * scale;
    const floorH = worldHeight * scale;
    const floorTop = floorBottom - floorH;

    // 2. Workshop Floor Sheet + Crisp Engineering CAD Grid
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

    const majorStep = worldWidth > 160 ? 20 : 10;
    const minorStep = majorStep / 2;

    ctx.lineWidth = 1;
    ctx.strokeStyle = 'rgba(15, 23, 42, 0.038)';
    ctx.beginPath();
    for (let gx = Math.ceil(x0 / minorStep) * minorStep; gx <= x0 + worldWidth; gx += minorStep) {
      const [sx] = screen(gx, y0);
      ctx.moveTo(sx, floorTop);
      ctx.lineTo(sx, floorBottom);
    }
    for (let gy = Math.ceil(y0 / minorStep) * minorStep; gy <= y0 + worldHeight; gy += minorStep) {
      const [, sy] = screen(x0, gy);
      ctx.moveTo(floorLeft, sy);
      ctx.lineTo(floorLeft + floorW, sy);
    }
    ctx.stroke();

    ctx.strokeStyle = 'rgba(2, 132, 199, 0.1)';
    ctx.beginPath();
    for (let gx = Math.ceil(x0 / majorStep) * majorStep; gx <= x0 + worldWidth; gx += majorStep) {
      const [sx] = screen(gx, y0);
      ctx.moveTo(sx, floorTop);
      ctx.lineTo(sx, floorBottom);
    }
    for (let gy = Math.ceil(y0 / majorStep) * majorStep; gy <= y0 + worldHeight; gy += majorStep) {
      const [, sy] = screen(x0, gy);
      ctx.moveTo(floorLeft, sy);
      ctx.lineTo(floorLeft + floorW, sy);
    }
    ctx.stroke();
    ctx.restore();

    // Crisp perimeter + engineering registration corners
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

    // 3. Functional areas, obstacles, exclusions
    const obstacleHatch = createDiagonalHatch(
      ctx,
      'rgba(100, 116, 139, 0.28)',
      'rgba(226, 232, 240, 0.72)',
      8,
    );
    const exclusionHatch = createDiagonalHatch(
      ctx,
      'rgba(225, 29, 72, 0.28)',
      'rgba(255, 228, 230, 0.68)',
      7,
    );

    for (const area of map.areas ?? []) {
      if (!area.polygon?.length) continue;
      ctx.beginPath();
      area.polygon.forEach(([px, py], i) => {
        const [sx, sy] = screen(px, py);
        if (i === 0) ctx.moveTo(sx, sy);
        else ctx.lineTo(sx, sy);
      });
      ctx.closePath();

      if (area.kind === 'exclusion') {
        ctx.fillStyle = exclusionHatch ?? 'rgba(255, 228, 230, 0.75)';
        ctx.fill();
        ctx.strokeStyle = '#e11d48';
        ctx.lineWidth = 1.25;
        ctx.stroke();
      } else if (area.kind === 'obstacle') {
        ctx.fillStyle = obstacleHatch ?? 'rgba(226, 232, 240, 0.85)';
        ctx.fill();
        ctx.strokeStyle = '#64748b';
        ctx.lineWidth = 1;
        ctx.stroke();
      } else {
        ctx.fillStyle = 'rgba(14, 165, 233, 0.08)';
        ctx.fill();
        ctx.save();
        ctx.setLineDash([4, 3]);
        ctx.strokeStyle = 'rgba(2, 132, 199, 0.35)';
        ctx.lineWidth = 1;
        ctx.stroke();
        ctx.restore();
      }
    }

    // 4. Two-pass Guide-Path Road Network
    const roadWidth = Math.max(3.5, Math.min(10, scale * 1.15));
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';

    const edgeGeom = new Map<string, [number, number][]>();
    for (const edge of map.edges) {
      const a = nodeMap.get(edge.src);
      const b = nodeMap.get(edge.dst);
      if (!a || !b) continue;
      const line: [number, number][] = edge.centerline ?? [
        [a.x, a.y],
        [b.x, b.y],
      ];
      edgeGeom.set(`${edge.src}|${edge.dst}`, line);
      if (!edgeGeom.has(`${edge.dst}|${edge.src}`)) {
        edgeGeom.set(`${edge.dst}|${edge.src}`, line);
      }
    }

    // 4a. Optional Spatial Congestion / Lock-Wait Corridor Heatmap (underlay)
    const heatmap = frame?.corridor_wait_heatmap;
    if (showHeatmap && heatmap && heatmap.max_waiting_s > 0) {
      ctx.save();
      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';
      for (const corr of heatmap.corridors) {
        if (corr.waiting_s <= 0 || corr.intensity <= 0) continue;
        const a = nodeMap.get(corr.src);
        const b = nodeMap.get(corr.dst);
        const line =
          edgeGeom.get(`${corr.src}|${corr.dst}`) ??
          (a && b ? ([[a.x, a.y], [b.x, b.y]] as [number, number][]) : null);
        if (!line || line.length < 2) continue;
        const intensity = Math.max(0, Math.min(1, corr.intensity));
        ctx.beginPath();
        line.forEach(([px, py], i) => {
          const [sx, sy] = screen(px, py);
          if (i === 0) ctx.moveTo(sx, sy);
          else ctx.lineTo(sx, sy);
        });
        ctx.strokeStyle = heatColor(intensity, 0.14 + 0.22 * intensity);
        ctx.lineWidth = roadWidth + 8 + 10 * intensity;
        ctx.stroke();

        ctx.strokeStyle = heatColor(intensity, 0.34 + 0.36 * intensity);
        ctx.lineWidth = roadWidth + 2 + 3 * intensity;
        ctx.stroke();
      }
      for (const hNode of heatmap.nodes) {
        if (hNode.waiting_s <= 0 || hNode.intensity <= 0) continue;
        const node = nodeMap.get(hNode.id);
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

    ctx.strokeStyle = 'rgba(148, 163, 184, 0.34)';
    ctx.lineWidth = roadWidth;
    ctx.beginPath();
    for (const edge of map.edges) {
      const a = nodeMap.get(edge.src);
      const b = nodeMap.get(edge.dst);
      if (!a || !b) continue;
      const line = edge.centerline ?? [
        [a.x, a.y],
        [b.x, b.y],
      ];
      line.forEach(([px, py], i) => {
        const [sx, sy] = screen(px, py);
        if (i === 0) ctx.moveTo(sx, sy);
        else ctx.lineTo(sx, sy);
      });
    }
    ctx.stroke();

    ctx.strokeStyle = 'rgba(2, 132, 199, 0.56)';
    ctx.lineWidth = 1.3;
    ctx.beginPath();
    for (const edge of map.edges) {
      const a = nodeMap.get(edge.src);
      const b = nodeMap.get(edge.dst);
      if (!a || !b) continue;
      const line = edge.centerline ?? [
        [a.x, a.y],
        [b.x, b.y],
      ];
      line.forEach(([px, py], i) => {
        const [sx, sy] = screen(px, py);
        if (i === 0) ctx.moveTo(sx, sy);
        else ctx.lineTo(sx, sy);
      });
    }
    ctx.stroke();

    ctx.strokeStyle = 'rgba(3, 105, 161, 0.52)';
    ctx.lineWidth = 1.1;
    for (const edge of map.edges) {
      const a = nodeMap.get(edge.src);
      const b = nodeMap.get(edge.dst);
      if (!a || !b) continue;
      const [ax, ay] = screen(a.x, a.y);
      const [bx, by] = screen(b.x, b.y);
      const dist = Math.hypot(bx - ax, by - ay);
      if (dist < 42) continue;
      const mx = (ax + bx) / 2;
      const my = (ay + by) / 2;
      const ang = Math.atan2(by - ay, bx - ax);
      const sz = 3.6;
      ctx.beginPath();
      ctx.moveTo(mx - sz * Math.cos(ang - 0.55), my - sz * Math.sin(ang - 0.55));
      ctx.lineTo(mx, my);
      ctx.lineTo(mx - sz * Math.cos(ang + 0.55), my - sz * Math.sin(ang + 0.55));
      ctx.stroke();
    }

    // 5. Nodes & Workstations
    const rawItems = map.nodes.map((node) => {
      const important = !['AISLE', 'junction', 'traffic'].includes(node.kind);
      const [x, y] = screen(node.x, node.y);
      const queueLen = stations.get(node.id)?.queue.length ?? 0;
      const flagged = flaggedNodes.has(node.id);
      const isSelected = node.id === selectedNodeId;

      if (flagged) {
        ctx.beginPath();
        ctx.arc(x, y, 10.5, 0, Math.PI * 2);
        ctx.fillStyle = 'rgba(225, 29, 72, 0.14)';
        ctx.fill();
        ctx.strokeStyle = '#e11d48';
        ctx.lineWidth = 1.5;
        ctx.stroke();
      }

      if (queueLen > 0) {
        ctx.beginPath();
        ctx.arc(x, y, 9.5, 0, Math.PI * 2);
        ctx.fillStyle = 'rgba(245, 158, 11, 0.2)';
        ctx.fill();
        ctx.strokeStyle = '#d97706';
        ctx.lineWidth = 1.5;
        ctx.stroke();
      }

      if (important) {
        const s = queueLen > 0 ? 8 : 6.8;
        drawRoundedRect(ctx, x - s / 2, y - s / 2, s, s, 2);
        ctx.fillStyle = queueLen > 0 ? '#f59e0b' : '#0284c7';
        ctx.fill();
        ctx.strokeStyle = '#ffffff';
        ctx.lineWidth = 1.25;
        ctx.stroke();
      } else {
        ctx.beginPath();
        ctx.arc(x, y, 2.5, 0, Math.PI * 2);
        ctx.fillStyle = '#94a3b8';
        ctx.fill();
      }

      if (isSelected) {
        ctx.beginPath();
        ctx.arc(x, y, 12.5, 0, Math.PI * 2);
        ctx.strokeStyle = '#0284c7';
        ctx.lineWidth = 2;
        ctx.stroke();
      }

      return { node, important, x, y };
    });

    // 6. AGV Fleet Rendering (high-contrast industrial vehicles on light floorplan)
    const grouped = new Map<
      string,
      { x: number; y: number; count: number; active: boolean; observed: boolean; yaw: number | null }
    >();
    for (const vehicle of vehicles) {
      const node = vehicle.node ? nodeMap.get(vehicle.node) : undefined;
      const xy = vehicle.xy ?? (node ? [node.x, node.y] : null);
      if (!xy || !xy.every(Number.isFinite)) continue;
      const [vx, vy] = screen(xy[0], xy[1]);
      const key = `${Math.round(vx / 4)},${Math.round(vy / 4)}`;
      const existing = grouped.get(key);
      if (!existing) {
        grouped.set(key, {
          x: vx,
          y: vy,
          count: 1,
          active: vehicle.state !== 'IDLE',
          observed: vehicle.state === 'OBSERVED',
          yaw: vehicle.yaw ?? null,
        });
      } else {
        existing.count += 1;
        existing.active ||= vehicle.state !== 'IDLE';
        existing.observed ||= vehicle.state === 'OBSERVED';
      }
    }

    for (const g of grouped.values()) {
      if (g.count === 1) {
        const accent = g.observed ? '#d97706' : g.active ? '#0284c7' : '#64748b';
        ctx.save();
        ctx.translate(g.x, g.y);
        if (g.yaw != null && Number.isFinite(g.yaw)) {
          ctx.rotate((-g.yaw * Math.PI) / 180);
        }
        ctx.beginPath();
        ctx.arc(0, 0, g.active || g.observed ? 8.5 : 6.2, 0, Math.PI * 2);
        ctx.fillStyle = g.observed
          ? 'rgba(217, 119, 6, 0.18)'
          : g.active
            ? 'rgba(2, 132, 199, 0.16)'
            : 'rgba(100, 116, 139, 0.12)';
        ctx.fill();
        drawRoundedRect(ctx, -5.5, -3.5, 11, 7, 2.2);
        ctx.fillStyle = '#0f172a';
        ctx.fill();
        ctx.strokeStyle = accent;
        ctx.lineWidth = 1.6;
        ctx.stroke();
        ctx.fillStyle = g.observed ? '#fbbf24' : g.active ? '#38bdf8' : '#cbd5e1';
        ctx.fillRect(2.5, -2, 2, 4);
        ctx.restore();
      } else {
        const r = Math.min(11.5, 7.2 + Math.log2(g.count) * 1.4);
        const accent = g.active ? '#0284c7' : '#64748b';
        ctx.beginPath();
        ctx.arc(g.x, g.y, r + 3.2, 0, Math.PI * 2);
        ctx.fillStyle = g.active ? 'rgba(2, 132, 199, 0.15)' : 'rgba(100, 116, 139, 0.12)';
        ctx.fill();

        ctx.beginPath();
        ctx.arc(g.x, g.y, r, 0, Math.PI * 2);
        ctx.fillStyle = '#ffffff';
        ctx.fill();
        ctx.strokeStyle = accent;
        ctx.lineWidth = 2;
        ctx.stroke();

        ctx.fillStyle = g.active ? '#0c4a6e' : '#334155';
        ctx.font = '700 9.5px "JetBrains Mono", Consolas, monospace';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(String(g.count), g.x, g.y + 0.5);
      }
    }

    // 7. Non-overlapping label placement
    const priority = (item: { node: MapNode; important: boolean }) =>
      (item.node.id === selectedNodeId ? 100 : 0) +
      (flaggedNodes.has(item.node.id) ? 20 : 0) +
      ((stations.get(item.node.id)?.queue.length ?? 0) > 0 ? 10 : 0) +
      (item.important ? 1 : 0);

    const ordered = [...rawItems].sort(
      (a, b) => priority(b) - priority(a) || a.node.id.localeCompare(b.node.id),
    );
    const accepted: Array<{ left: number; top: number; right: number; bottom: number }> = [];
    const nextPlaced: PlacedNode[] = [];

    for (const item of ordered) {
      const inside = item.x >= 0 && item.x <= width && item.y >= 0 && item.y <= height;
      const measured = labelDimsRef.current.get(item.node.id);
      const estW = measured?.w ?? Math.ceil(item.node.id.length * 6.8 + 12);
      const estH = measured?.h ?? 20;

      const labelLeft = Math.round(item.x + 9);
      const labelTop = Math.round(item.y - estH - 4);
      const box = {
        left: labelLeft,
        top: labelTop,
        right: labelLeft + estW,
        bottom: labelTop + estH,
      };
      const collides =
        !inside ||
        box.left < 6 ||
        box.right > width - 6 ||
        box.top < 62 ||
        box.bottom > height - 76 ||
        accepted.some(
          (other) =>
            box.left < other.right + 4 &&
            box.right + 4 > other.left &&
            box.top < other.bottom + 3 &&
            box.bottom + 3 > other.top,
        );

      if (!collides) {
        accepted.push(box);
      }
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

    mapView.dataset.scaleX = String(scale);
    mapView.dataset.scaleY = String(scale);
    mapView.dataset.zoom = String(zoom);
    mapView.dataset.scenario = map.scenario_id ?? 'legacy';
    mapView.dataset.nodes = String(rawItems.length);
    mapView.dataset.vehicles = String(vehicles.length);
    mapView.dataset.obstacles = String(
      (map.areas ?? []).filter((a) => ['exclusion', 'obstacle'].includes(a.kind)).length,
    );
    mapView.dataset.visibleLabels = String(accepted.length);
    mapView.dataset.heatmap = showHeatmap ? 'on' : 'off';
    mapView.dataset.heatmapMaxWait = String(frame?.corridor_wait_heatmap?.max_waiting_s ?? 0);

    setPlaced(nextPlaced);
  }, [map, frame, showHeatmap, viewportSize, worldMetrics, zoom, center, nodeMap, stations, flaggedNodes, vehicles, selectedNodeId]);

  useEffect(() => {
    drawScene();
  }, [drawScene]);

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
    if (changed) {
      drawScene();
    }
  }, [placed, drawScene]);

  const applyZoom = (level: number) => {
    const view = viewRef.current;
    const clamped = Math.max(0.6, Math.min(6, level));
    setZoom(clamped);
    if (clamped === 1) {
      setCenter(null);
    } else if (selectedNode) {
      setCenter([selectedNode.x, selectedNode.y]);
    } else if (view) {
      setCenter([view.cx, view.cy]);
    }
  };

  const panBy = (dx: number, dy: number) => {
    const view = viewRef.current;
    if (!view) return;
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
    if (!drag) return;
    if (Math.abs(event.clientX - drag.x) > 2 || Math.abs(event.clientY - drag.y) > 2) {
      drag.moved = true;
    }
    setCenter([
      drag.cx - (event.clientX - drag.x) / drag.scale,
      drag.cy + (event.clientY - drag.y) / drag.scale,
    ]);
  };

  const handlePointerEnd = () => {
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
    const count = vehicles.filter((v) => v.node === selectedNode.id).length;
    const queue = st?.queue ?? [];
    return (
      `${selectedNode.id} · ${selectedNode.kind} · (${selectedNode.x}, ${selectedNode.y}) m · ${count} ${t.agvsAtNode}` +
      (st ? ` · ${queue.length} ${t.queuedUnit}${queue.length ? ` (${queue.join(', ')})` : ''}` : '')
    );
  }, [selectedNode, stations, vehicles, t]);

  const metaSummary = map?.nodes.length
    ? `${map.scenario_id ?? 'legacy'} · ${map.nodes.length} ${t.nodesUnit} · ${Math.round(worldMetrics.worldWidth)} × ${Math.round(worldMetrics.worldHeight)} m · ${vehicles.length} ${t.vehiclesUnit}`
    : '';

  return (
    <section
      id="fleet"
      aria-labelledby="fleet-title"
      className="relative flex-1 min-w-0 min-h-0 flex flex-col overflow-hidden bg-[#f1f5f9] border-x border-slate-200"
    >
      <h2 id="fleet-title" className="sr-only">
        {t.fleetMapTitle}
      </h2>

      {/* Full-bleed Architectural Digital-Twin Viewport */}
      <div
        id="fleet-map"
        ref={mapViewRef}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerEnd}
        onLostPointerCapture={handlePointerEnd}
        onWheel={handleWheel}
        className="relative flex-1 w-full h-full overflow-hidden touch-none select-none cursor-grab active:cursor-grabbing"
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

        {/* Interactive Hit Targets */}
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
              style={{ left: `${item.x}px`, top: `${item.y}px` }}
              onClick={() => {
                if (!dragRef.current?.moved) onInspectNode(item.node);
              }}
            />
          ))}
        </div>

        {/* Top Floating HUDs (wrapped flex container prevents overlap at 1440px) */}
        <div className="hud-interactive absolute top-2.5 inset-x-2.5 z-10 flex flex-wrap items-start justify-between gap-2 pointer-events-none">
          <div className="scada-hud rounded-lg px-2.5 py-1.5 flex items-center gap-2.5 pointer-events-auto">
            <div>
              <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                {t.fleetMapTitle}
              </div>
              <p id="map-meta" className="text-[11px] font-mono-num text-sky-800 font-semibold">
                {metaSummary || '—'}
              </p>
            </div>
            <div className="h-6 w-px bg-slate-200 hidden sm:block" />
            <div className="hidden sm:flex items-center gap-2.5 text-[11px] font-mono-num">
              <div className="flex flex-col">
                <span className="text-[10px] text-slate-500">{t.activeFleet}</span>
                <span className="text-slate-900 font-semibold">
                  <span className="text-sky-700">{activeVehicleCount}</span> / {vehicles.length}
                </span>
              </div>
              <div className="flex flex-col">
                <span className="text-[10px] text-slate-500">{t.queuedNodes}</span>
                <span className={queuedStationCount > 0 ? 'text-amber-700 font-bold' : 'text-slate-700 font-semibold'}>
                  {queuedStationCount}
                </span>
              </div>
            </div>
          </div>

          <div className="scada-hud rounded-lg p-1 flex items-center gap-1 pointer-events-auto">
            <button
              id="toggle-heatmap"
              type="button"
              aria-pressed={showHeatmap}
              onClick={() => setShowHeatmap((v) => !v)}
              className={`inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] font-medium cursor-pointer transition ${
                showHeatmap
                  ? 'bg-amber-50 border border-amber-400 text-amber-800 font-semibold shadow-[0_1px_2px_rgba(245,158,11,0.16)]'
                  : 'text-slate-700 hover:bg-sky-50 hover:text-sky-700 border border-transparent'
              }`}
            >
              <Flame className={`w-3 h-3 ${showHeatmap ? 'text-orange-600' : 'text-slate-500'}`} />
              {t.congestionHeatmap}
            </button>
            <div className="w-px h-4 bg-slate-200 mx-0.5" />
            <button
              id="zoom-fit"
              type="button"
              onClick={() => applyZoom(1)}
              className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] font-medium text-slate-700 hover:bg-sky-50 hover:text-sky-700 cursor-pointer transition"
            >
              <Maximize2 className="w-3 h-3" />
              {t.fit}
            </button>
            <button
              id="zoom-detail"
              type="button"
              onClick={() => applyZoom(1.65)}
              className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] font-medium text-slate-700 hover:bg-sky-50 hover:text-sky-700 cursor-pointer transition"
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
              <Minus className="w-3.5 h-3.5" />
            </button>
            <span className="text-[10.5px] font-mono-num text-slate-700 font-medium min-w-[36px] text-center">
              {Math.round(zoom * 100)}%
            </span>
            <button
              type="button"
              aria-label="Zoom in"
              onClick={() => applyZoom(zoom * 1.25)}
              className="p-1 rounded text-slate-600 hover:bg-slate-100 hover:text-slate-900 cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" />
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
                <ArrowLeft className="w-3.5 h-3.5" />
              </button>
              <button
                id="pan-up"
                type="button"
                aria-label={t.panUp}
                onClick={() => panBy(0, 1)}
                className="p-1 rounded text-slate-600 hover:bg-slate-100 hover:text-sky-700 cursor-pointer"
              >
                <ArrowUp className="w-3.5 h-3.5" />
              </button>
              <button
                id="pan-down"
                type="button"
                aria-label={t.panDown}
                onClick={() => panBy(0, -1)}
                className="p-1 rounded text-slate-600 hover:bg-slate-100 hover:text-sky-700 cursor-pointer"
              >
                <ArrowDown className="w-3.5 h-3.5" />
              </button>
              <button
                id="pan-right"
                type="button"
                aria-label={t.panRight}
                onClick={() => panBy(1, 0)}
                className="p-1 rounded text-slate-600 hover:bg-slate-100 hover:text-sky-700 cursor-pointer"
              >
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        </div>

        {/* Bottom Floating HUDs: Legend + Node Inspector (wrapped flex prevents overlap) */}
        <div className="hud-interactive absolute bottom-2.5 inset-x-2.5 z-10 flex flex-wrap items-end justify-between gap-2 pointer-events-none">
          <div className="scada-hud rounded-lg px-2.5 py-1.5 flex flex-wrap items-center gap-2.5 text-[11px] font-medium text-slate-700 pointer-events-auto">
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-sm bg-slate-500" />
              {t.legendIdle}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-sm bg-sky-600" />
              {t.legendAssigned}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-full bg-amber-500" />
              {t.legendQueue}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-sm bg-slate-300 border border-slate-500" />
              {t.legendObstacle}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-sm bg-rose-200 border border-rose-500" />
              {t.legendExclusion}
            </span>
            {showHeatmap && (frame?.corridor_wait_heatmap?.max_waiting_s ?? 0) > 0 && (
              <span className="inline-flex items-center gap-1.5 pl-2 border-l border-slate-200 text-orange-800 font-mono-num">
                <span className="w-5 h-2 rounded-full bg-gradient-to-r from-amber-400 via-orange-500 to-rose-600" />
                {t.heatmapMaxWait}: {frame?.corridor_wait_heatmap?.max_waiting_s.toFixed(0)}s
              </span>
            )}
          </div>

          <div className="scada-hud rounded-lg px-2.5 py-1.5 flex flex-col gap-1 max-w-[330px] pointer-events-auto">
            <div className="flex items-center gap-1.5">
              <Crosshair className="w-3.5 h-3.5 text-sky-600 shrink-0" />
              <label
                htmlFor="node-picker"
                className="text-[11px] font-medium text-slate-600 shrink-0 flex items-center gap-1"
              >
                <Search className="w-3 h-3" />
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
                className="scada-input text-[11px] font-mono-num px-2 py-0.5 flex-1 min-w-[115px]"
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
              className="text-[10.5px] font-mono-num text-slate-700 leading-snug truncate"
            >
              {nodeDetailText}
            </output>
          </div>
        </div>
      </div>
    </section>
  );
}
