import { Activity, AlertOctagon, CheckCircle2, Clock } from 'lucide-react';
import type { Dictionary } from '../lib/i18n';
import type { FramePayload } from '../lib/types';

interface ShiftTaktPanelProps {
  t: Dictionary;
  frame: FramePayload | null;
}

interface MetricSpec {
  key:
    | 'working_hours'
    | 'in_shift_completions'
    | 'throughput_per_working_hour'
    | 'utilization'
    | 'takt_s_per_wagon'
    | 'critical_path';
  labelKey:
    | 'metricWorkingHours'
    | 'metricCompletions'
    | 'metricThroughput'
    | 'metricUtilization'
    | 'metricTakt'
    | 'metricCriticalPath';
  digits: number;
  factor?: number;
  suffix?: string;
  accent: string;
}

const METRICS: MetricSpec[] = [
  { key: 'working_hours', labelKey: 'metricWorkingHours', digits: 3, accent: 'border-t-sky-500' },
  { key: 'in_shift_completions', labelKey: 'metricCompletions', digits: 0, accent: 'border-t-emerald-500' },
  { key: 'throughput_per_working_hour', labelKey: 'metricThroughput', digits: 2, accent: 'border-t-cyan-500' },
  { key: 'utilization', labelKey: 'metricUtilization', digits: 1, factor: 100, suffix: '%', accent: 'border-t-amber-500' },
  { key: 'takt_s_per_wagon', labelKey: 'metricTakt', digits: 1, accent: 'border-t-indigo-500' },
  { key: 'critical_path', labelKey: 'metricCriticalPath', digits: 1, accent: 'border-t-rose-500' },
];

export function ShiftTaktPanel({ t, frame }: ShiftTaktPanelProps) {
  const rf = frame?.state?.rf_mars;
  const intervals = rf?.shift_calendar?.intervals;
  const hours = intervals?.reduce((total, [start, end]) => total + (end - start) / 3600, 0);
  const paths = Object.values(rf?.critical_paths ?? {}).map((p) => p.lower_bound_s);
  const data: Record<string, number | null | undefined> = {
    ...(rf?.shift ?? {}),
    critical_path: paths.length ? Math.max(...paths) : null,
  };
  const utilRaw = data.utilization;
  const utilPct =
    typeof utilRaw === 'number' && Number.isFinite(utilRaw)
      ? Math.min(100, Math.max(0, utilRaw * 100))
      : null;

  const slack = rf?.minimum_slack;
  const isNegativeSlack = slack != null && slack.slack_s < 0;

  return (
    <section
      id="shift-takt"
      aria-labelledby="shift-title"
      className="flex flex-col gap-2.5 pb-3 border-b border-slate-200"
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Activity className="w-3.5 h-3.5 text-sky-600" />
          <h2
            id="shift-title"
            className="text-[12px] font-bold tracking-wide text-slate-800 uppercase"
          >
            {t.shiftTaktTitle}
          </h2>
        </div>
        <output
          id="active-shift"
          className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-mono-num font-semibold bg-sky-50 border border-sky-200 text-sky-800"
        >
          <Clock className="w-3 h-3" />
          {hours == null ? 'N/A' : `${hours}${t.activeShiftSuffix}`}
        </output>
      </div>

      {/* 2x3 KPI Metric Cards */}
      <div className="grid grid-cols-2 gap-2">
        {METRICS.map((m) => {
          const val = data[m.key];
          const formatted =
            typeof val === 'number' && Number.isFinite(val)
              ? (val * (m.factor ?? 1)).toFixed(m.digits) + (m.suffix ?? '')
              : 'N/A';

          return (
            <div
              key={m.key}
              className={`rounded-lg border border-slate-200 border-t-2 ${m.accent} bg-slate-50/75 px-2.5 py-2 flex flex-col justify-between gap-1`}
            >
              <span className="text-[10.5px] font-medium text-slate-500 truncate">{t[m.labelKey]}</span>
              <strong
                data-metric={m.key}
                className={`text-[15px] font-mono-num font-bold tracking-tight ${
                  formatted === 'N/A' ? 'text-slate-400' : 'text-slate-900'
                }`}
              >
                {formatted}
              </strong>
              {m.key === 'utilization' && (
                <div className="w-full h-1.5 rounded-full bg-slate-200 overflow-hidden mt-0.5">
                  <div
                    className={`h-full rounded-full transition-all duration-300 ${
                      utilPct == null
                        ? 'w-0'
                        : utilPct > 90
                          ? 'bg-rose-500'
                          : utilPct > 70
                            ? 'bg-amber-500'
                            : 'bg-sky-500'
                    }`}
                    style={{ width: `${utilPct ?? 0}%` }}
                  />
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* Queue Slack Status Banner */}
      <div
        className={`rounded-lg border px-2.5 py-2 flex items-start gap-2 ${
          isNegativeSlack
            ? 'border-rose-300 bg-rose-50 text-rose-800'
            : slack
              ? 'border-emerald-300 bg-emerald-50 text-emerald-800'
              : 'border-slate-200 bg-slate-50 text-slate-500'
        }`}
      >
        {isNegativeSlack ? (
          <AlertOctagon className="w-4 h-4 text-rose-600 shrink-0 mt-0.5" />
        ) : (
          <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
        )}
        <p id="queue-slack" role="status" className="text-[11px] font-mono-num font-medium leading-snug break-words">
          {slack
            ? `${isNegativeSlack ? t.negativeQueueSlack : t.minimumQueueSlack} · ${t.wagonPrefix} ${slack.wagon_id} · ${slack.station_id} · ${slack.slack_s.toFixed(1)} s`
            : t.queueSlackNa}
        </p>
      </div>
    </section>
  );
}
