import { useCallback, useEffect, useRef, useState } from 'react';
import { GanttChartSquare, X } from 'lucide-react';
import type { Dictionary } from '../lib/i18n';
import type { FramePayload, GanttBar, GanttProjectionData } from '../lib/types';
import { fetchPinnedProjection } from '../lib/api';

interface GanttPanelProps {
  t: Dictionary;
  sessionId: string | null;
  frame: FramePayload | null;
  onInspectBar: (pinnedFrame: FramePayload, bar: GanttBar) => void;
}

interface LaneEntry {
  key: string;
  label: string;
  laneType: string;
  kind: 'production' | 'transport';
  bars: GanttBar[];
}

function packLaneBars(bars: GanttBar[], zero: number, span: number) {
  const sorted = [...bars].sort((a, b) => a.start_s - b.start_s);
  const rows: number[] = [];
  const placed = sorted.map((bar) => {
    let slot = rows.findIndex((stop) => stop <= bar.start_s);
    if (slot === -1) slot = rows.length;
    rows[slot] = Math.max(bar.end_s, bar.start_s + span * 0.013);
    const leftPct = (100 * (bar.start_s - zero)) / span;
    const widthPct = (100 * (bar.end_s - bar.start_s)) / span;
    return { bar, slot, leftPct, widthPct };
  });
  return { placed, rowCount: rows.length };
}

export function GanttPanel({ t, sessionId, frame, onInspectBar }: GanttPanelProps) {
  const timelineRef = useRef<HTMLDivElement | null>(null);
  const latestFrameRef = useRef<FramePayload | null>(null);
  const renderedFrameRef = useRef<FramePayload | null>(null);
  const sessionRef = useRef<string | null>(null);
  const timerRef = useRef<number | null>(null);
  const inFlightRef = useRef<FramePayload | null>(null);

  const [data, setData] = useState<GanttProjectionData | null>(null);
  const [pinnedFrame, setPinnedFrame] = useState<FramePayload | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [selection, setSelection] = useState<GanttBar | null>(null);

  const scheduleFetch = useCallback(() => {
    const current = latestFrameRef.current;
    if (
      timerRef.current !== null ||
      inFlightRef.current !== null ||
      !current ||
      renderedFrameRef.current === current ||
      timelineRef.current?.contains(document.activeElement)
    ) {
      return;
    }

    if (!current.state?.rf_mars && !current.state?.whole_line) {
      renderedFrameRef.current = current;
      return;
    }

    const delay = renderedFrameRef.current ? 240 : 0;
    timerRef.current = window.setTimeout(async () => {
      timerRef.current = null;
      const pinned = latestFrameRef.current;
      if (!pinned || timelineRef.current?.contains(document.activeElement)) return;
      inFlightRef.current = pinned;
      try {
        const res = await fetchPinnedProjection<GanttProjectionData>('gantt', pinned);
        if (
          sessionRef.current === pinned.session_id &&
          !timelineRef.current?.contains(document.activeElement)
        ) {
          renderedFrameRef.current = pinned;
          setPinnedFrame(pinned);
          setData(res.data);
          setStatusMessage(null);
        }
      } catch (err) {
        if (sessionRef.current === pinned.session_id) {
          renderedFrameRef.current = pinned;
          setStatusMessage(err instanceof Error ? err.message : String(err));
        }
      } finally {
        inFlightRef.current = null;
        scheduleFetch();
      }
    }, delay);
  }, []);

  useEffect(() => {
    if (sessionRef.current !== sessionId) {
      sessionRef.current = sessionId;
      if (timerRef.current !== null) {
        clearTimeout(timerRef.current);
        timerRef.current = null;
      }
      renderedFrameRef.current = null;
      inFlightRef.current = null;
      setData(null);
      setPinnedFrame(null);
      setSelection(null);
      setStatusMessage(sessionId ? t.ganttWaitingMsg : t.ganttIdleMsg);
    }
  }, [sessionId, t.ganttIdleMsg, t.ganttWaitingMsg]);

  useEffect(() => {
    latestFrameRef.current = frame;
    scheduleFetch();
  }, [frame, scheduleFetch]);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) clearTimeout(timerRef.current);
    };
  }, []);

  const available = Boolean(data?.available && pinnedFrame);
  const interval = data?.interval_s ?? [0, 1];
  const [zero, end] = interval;
  const span = Math.max(1, end - zero);

  const rfBars = (data?.production_bars ?? []).filter((b) => b.domain === 'rf_mars');
  const wholeBars = (data?.production_bars ?? []).filter((b) => b.domain === 'whole_line');

  const groups: Array<{ title: string; lanes: LaneEntry[] }> = data
    ? [
        {
          title: t.rfMarsLinesGroup,
          lanes: [
            ...data.rf_mars_line_ids.map((id) => ({
              key: `rf-line:${id}`,
              label: id,
              laneType: 'rf-line',
              kind: 'production' as const,
              bars: rfBars.filter((b) => b.line_id === id),
            })),
            ...data.rf_mars_shared_lanes.map(({ id, label }) => ({
              key: `rf-shared:${id}`,
              label,
              laneType: 'rf-shared',
              kind: 'production' as const,
              bars: rfBars.filter((b) => b.line_id === id),
            })),
          ],
        },
        {
          title: t.wholeLineStagesGroup,
          lanes: data.whole_line_stage_ids.map((id) => ({
            key: `whole-stage:${id}`,
            label: id,
            laneType: 'whole-stage',
            kind: 'production' as const,
            bars: wholeBars.filter((b) => b.stage_id === id),
          })),
        },
        {
          title: t.agvTransportGroup,
          lanes: (['rf_mars', 'whole_line'] as const).map((domain) => ({
            key: `transport:${domain}`,
            label: domain === 'rf_mars' ? t.rfMarsAgvsLane : t.wholeLineAgvsLane,
            laneType: `${domain}-transport`,
            kind: 'transport' as const,
            bars: (data.transport_bars ?? []).filter((b) => b.domain === domain),
          })),
        },
      ]
    : [];

  return (
    <section
      id="gantt"
      aria-labelledby="gantt-title"
      className="h-full flex flex-col min-h-0 bg-white border-t border-slate-200"
    >
      {/* Compact Dock Header */}
      <div className="shrink-0 h-9 px-3.5 border-b border-slate-200 flex items-center justify-between gap-3 bg-slate-50/90">
        <div className="flex items-center gap-2 min-w-0">
          <GanttChartSquare className="w-3.5 h-3.5 text-sky-600 shrink-0" />
          <h2
            id="gantt-title"
            className="text-[12px] font-bold tracking-wide text-slate-800 uppercase truncate"
          >
            {t.ganttTitle}
          </h2>
          <div className="hidden md:flex items-center gap-2.5 ml-3 text-[10.5px] font-medium text-slate-500">
            <span className="inline-flex items-center gap-1">
              <span className="w-2.5 h-2 rounded-xs bg-sky-500" />
              RF-MARS / 18-Stage
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="w-2.5 h-2 rounded-xs bg-teal-500" />
              AGV
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="w-2.5 h-2 rounded-xs bg-amber-400 border border-amber-600/40" />
              Linked
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <output
            id="gantt-pin"
            className="text-[11px] font-mono-num font-semibold text-sky-800 bg-sky-50 border border-sky-200 rounded px-2 py-0.5 empty:hidden"
          >
            {pinnedFrame ? `${t.revisionPrefix} ${pinnedFrame.state_revision}` : ''}
          </output>
          <button
            id="clear-highlight"
            type="button"
            hidden={!selection}
            onClick={() => setSelection(null)}
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-semibold bg-amber-50 border border-amber-300 text-amber-800 hover:bg-amber-100 cursor-pointer"
          >
            <X className="w-3 h-3" />
            {t.clearSelection}
          </button>
        </div>
      </div>

      {/* Empty / Loading Status */}
      <p
        id="gantt-status"
        hidden={available}
        className="px-4 py-4 text-[12px] text-slate-500 font-mono-num"
      >
        {statusMessage ?? t.ganttIdleMsg}
      </p>

      {/* Scrollable Timeline Canvas */}
      <div
        ref={timelineRef}
        className="timeline flex-1 min-h-0 overflow-auto bg-white"
        aria-label="Production and AGV transport timeline"
        tabIndex={0}
        hidden={!available}
        onBlur={() => window.setTimeout(scheduleFetch, 0)}
      >
        {available && pinnedFrame && (
          <div className="min-w-[700px]">
            {/* Sticky Time Axis */}
            <div className="axis sticky top-0 z-20 grid grid-cols-[190px_minmax(520px,1fr)] min-h-[28px] border-b border-slate-200 bg-slate-100 shadow-[0_1px_3px_rgba(15,23,42,0.06)]">
              <div className="lane-name sticky left-0 z-30 bg-slate-100 px-3 py-1.5 text-[11px] font-semibold text-slate-700 border-r border-slate-200">
                {t.simTimeAxis}
              </div>
              <div
                className="track gantt-track flex items-center justify-between px-2 text-[10.5px] font-mono-num font-medium text-slate-600"
                data-end={String(end)}
              >
                {[0, 1, 2, 3, 4].map((idx) => (
                  <span key={idx}>{(zero + ((end - zero) * idx) / 4).toFixed(0)} s</span>
                ))}
              </div>
            </div>

            {/* Lane Groups */}
            {groups.map((group) => (
              <div key={group.title}>
                <div className="timeline-group grid grid-cols-[190px_minmax(520px,1fr)] min-h-[24px] border-b border-slate-200 bg-sky-50/75">
                  <div className="lane-name sticky left-0 z-10 bg-sky-50 px-3 py-1 text-[10.5px] font-bold uppercase tracking-wider text-sky-800 border-r border-slate-200">
                    {group.title}
                  </div>
                  <div className="track gantt-track" />
                </div>

                {group.lanes.map((lane) => {
                  const { placed, rowCount } = packLaneBars(lane.bars, zero, span);
                  const minHeight = Math.max(26, 22 * rowCount + 6);
                  return (
                    <div
                      key={lane.key}
                      data-lane={lane.laneType}
                      className="timeline-row grid grid-cols-[190px_minmax(520px,1fr)] border-b border-slate-100 hover:bg-slate-50 transition-colors"
                    >
                      <div className="lane-name sticky left-0 z-10 bg-slate-50/90 px-3 py-1 text-[11px] font-mono-num text-slate-700 font-medium border-r border-slate-200 truncate">
                        {lane.label}
                      </div>
                      <div className="track gantt-track" style={{ minHeight: `${minHeight}px` }}>
                        {placed.map(({ bar, slot, leftPct, widthPct }, idx) => {
                          const isRelated = Boolean(
                            selection &&
                              (bar.job_id === selection.job_id ||
                                (selection.carrier_id && bar.carrier_id === selection.carrier_id)),
                          );
                          const description = `${bar.job_id}${
                            bar.carrier_id ? ` · ${t.carrierPrefix} ${bar.carrier_id}` : ''
                          }${bar.bay_id ? ` · ${t.bayPrefix} ${bar.bay_id}` : ''} · ${lane.label} · ${bar.start_s.toFixed(1)}–${bar.end_s.toFixed(1)} s · ${bar.status}`;
                          return (
                            <button
                              key={`${bar.job_id}-${bar.start_s}-${idx}`}
                              type="button"
                              className={`bar${isRelated ? ' related' : ''}`}
                              data-job={bar.job_id}
                              data-carrier={bar.carrier_id ?? ''}
                              data-kind={lane.kind}
                              data-status={bar.status}
                              data-start={String(bar.start_s)}
                              data-end={String(bar.end_s)}
                              data-revision={String(pinnedFrame.state_revision)}
                              title={description}
                              aria-label={description}
                              style={{
                                left: `min(calc(100% - 7px), ${leftPct}%)`,
                                width: `${Math.max(0.5, widthPct)}%`,
                                top: `${4 + 21 * slot}px`,
                              }}
                              onClick={() => {
                                setSelection(bar);
                                onInspectBar(pinnedFrame, bar);
                              }}
                            >
                              {bar.carrier_id && lane.kind === 'transport'
                                ? bar.carrier_id
                                : bar.job_id}
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  );
                })}
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
