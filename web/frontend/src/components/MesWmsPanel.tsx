import { Boxes, ClipboardList, RefreshCw, Zap } from 'lucide-react';
import type { Dictionary } from '../lib/i18n';
import type { FramePayload } from '../lib/types';

interface MesWmsPanelProps {
  t: Dictionary;
  frame: FramePayload | null;
  busy: boolean;
  onExpediteWorkorder?: (workorderId: string, wagonId?: string | null) => void;
  onReplenishSku?: (sku: string) => void;
}

const SUBLINE_TAGS: Array<{ key: string; short: string }> = [
  { key: 'bogie', short: 'BG' },
  { key: 'wheelset', short: 'WS' },
  { key: 'coupler', short: 'CP' },
  { key: 'brake_valve', short: 'BV' },
  { key: 'asrs_warehouse', short: 'ASRS' },
];

const KEY_SKUS = ['bearing', 'seal', 'brake_shoe', 'bogie_cradle', 'wheelset_saddle', 'wagon_overhauled'];

export function MesWmsPanel({
  t,
  frame,
  busy,
  onExpediteWorkorder,
  onReplenishSku,
}: MesWmsPanelProps) {
  const sk = frame?.state?.subline_kitting;
  const mw = frame?.state?.mes_wms;
  const liveInteractive =
    frame?.data_source === 'SIMULATION_LIVE' &&
    Boolean(onExpediteWorkorder) &&
    Boolean(onReplenishSku);

  if (!sk && !mw) {
    return (
      <section
        id="mes-wms-panel"
        aria-labelledby="mes-wms-title"
        className="flex flex-col gap-2 pt-2 border-t border-slate-200"
      >
        <div className="flex items-center gap-2">
          <Boxes className="w-3.5 h-3.5 text-sky-600" />
          <h2 id="mes-wms-title" className="text-[12px] font-bold tracking-wide text-slate-800 uppercase">
            {t.mesWmsTitle}
          </h2>
        </div>
        <p className="text-[11px] text-slate-500">{t.noMesWmsMsg}</p>
      </section>
    );
  }

  const agvPct =
    typeof sk?.cross_line_agv_ratio === 'number'
      ? `${(sk.cross_line_agv_ratio * 100).toFixed(0)}%`
      : '100%';
  const covPct =
    typeof sk?.completed_wagon_coverage_ratio === 'number'
      ? `${(sk.completed_wagon_coverage_ratio * 100).toFixed(0)}%`
      : 'N/A';
  const asrsCovPct =
    typeof sk?.asrs_physical_coverage_ratio === 'number'
      ? `${(sk.asrs_physical_coverage_ratio * 100).toFixed(0)}%`
      : 'N/A';
  const conservationOk = mw?.summary?.conservation_ok ?? true;
  const stockoutHolds = mw?.summary?.stockout_hold_count ?? 0;
  const replenDone = mw?.summary?.replenishment_completed_count ?? 0;
  const workorders = (mw?.workorders ?? []).slice(0, 5);
  const invMap = new Map((mw?.inventory ?? []).map((item) => [item.sku, item]));
  const stockRows = KEY_SKUS.map((sku) => invMap.get(sku)).filter(Boolean);
  const txCount = mw?.summary?.transaction_count ?? mw?.transactions?.length ?? 0;

  return (
    <section
      id="mes-wms-panel"
      aria-labelledby="mes-wms-title"
      className="flex flex-col gap-2.5 pt-2 border-t border-slate-200"
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <Boxes className="w-3.5 h-3.5 text-sky-600 shrink-0" />
          <h2 id="mes-wms-title" className="text-[12px] font-bold tracking-wide text-slate-800 uppercase truncate">
            {t.mesWmsTitle}
          </h2>
        </div>
        <span className="text-[10px] font-mono-num font-bold px-1.5 py-0.5 rounded bg-emerald-50 border border-emerald-200 text-emerald-700 shrink-0">
          {t.agvCrossLineRatio}: {agvPct}
        </span>
      </div>

      {/* 4 Sublines + ASRS Badges */}
      <div className="grid grid-cols-5 gap-1">
        {SUBLINE_TAGS.map(({ key, short }) => {
          const cnt = sk?.sublines?.[key];
          const transfers =
            key === 'asrs_warehouse'
              ? cnt?.asrs_transfers ?? 0
              : (cnt?.outbound_agv ?? 0) + (cnt?.return_agv ?? 0);
          return (
            <div
              key={key}
              data-subline={key}
              className="rounded border border-slate-200 bg-slate-50 px-1.5 py-1 flex flex-col items-center"
            >
              <span className="text-[10px] font-bold text-slate-700 font-mono-num">{short}</span>
              <span className="text-[10.5px] font-mono-num text-sky-700 font-semibold">{transfers}</span>
            </div>
          );
        })}
      </div>

      <div className="flex items-center justify-between text-[10.5px] text-slate-600 font-mono-num">
        <span>
          {t.asrsTxLabel}: <strong>{sk?.asrs_transactions ?? 0}</strong> ({txCount} WMS)
        </span>
        <span>
          {t.reworkCountLabel}: <strong>{sk?.rework_events ?? 0}</strong> (≤{sk?.rework_cap ?? 1})
        </span>
      </div>

      <div className="grid grid-cols-2 gap-1 text-[10px] font-mono-num">
        <div className="rounded border border-slate-200 bg-white px-1.5 py-1 flex items-center justify-between">
          <span className="text-slate-500">{t.coverageRatioLabel}</span>
          <strong className="text-slate-800">{covPct} / ASRS {asrsCovPct}</strong>
        </div>
        <div className="rounded border border-slate-200 bg-white px-1.5 py-1 flex items-center justify-between">
          <span className="text-slate-500">{t.wmsConservationLabel}</span>
          <strong className={conservationOk ? 'text-emerald-700' : 'text-rose-700'}>
            {conservationOk ? 'OK' : 'WARN'} ({stockoutHolds}/{replenDone})
          </strong>
        </div>
      </div>

      {/* MES Workorders */}
      <div className="rounded-lg border border-slate-200 bg-slate-50/75 p-2 flex flex-col gap-1.5">
        <div className="flex items-center justify-between">
          <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-slate-700">
            <ClipboardList className="w-3 h-3 text-sky-600" />
            {t.mesWorkordersLabel}
          </span>
          <span className="text-[10px] font-mono-num text-slate-500">
            {mw?.summary?.workorder_count ?? workorders.length}
          </span>
        </div>
        {workorders.length === 0 ? (
          <p className="text-[10.5px] text-slate-500">N/A</p>
        ) : (
          <div className="flex flex-col gap-1">
            {workorders.map((wo) => (
              <div
                key={wo.workorder_id}
                className="flex items-center justify-between gap-1.5 text-[10.5px] font-mono-num bg-white border border-slate-200 rounded px-1.5 py-1"
              >
                <span className="font-semibold text-slate-800 truncate">{wo.workorder_id}</span>
                <span
                  className={`px-1 rounded text-[9.5px] ${
                    wo.expedited
                      ? 'bg-amber-100 text-amber-800 font-bold'
                      : wo.status === 'completed'
                      ? 'bg-emerald-50 text-emerald-700'
                      : 'bg-slate-100 text-slate-600'
                  }`}
                >
                  {wo.expedited ? 'EXP' : wo.status}
                </span>
                {liveInteractive && onExpediteWorkorder && (
                  <button
                    type="button"
                    disabled={busy || Boolean(wo.expedited)}
                    onClick={() => onExpediteWorkorder(wo.workorder_id, wo.wagon_id)}
                    className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-amber-50 border border-amber-300 text-amber-800 hover:bg-amber-100 disabled:opacity-40 cursor-pointer text-[9.5px]"
                  >
                    <Zap className="w-2.5 h-2.5" />
                    {t.expediteBtn}
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* WMS ASRS Stock */}
      <div className="rounded-lg border border-slate-200 bg-slate-50/75 p-2 flex flex-col gap-1.5">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-semibold text-slate-700">{t.wmsInventoryLabel}</span>
          <span className="text-[10px] font-mono-num text-slate-500">
            {mw?.summary?.sku_count ?? (mw?.inventory?.length ?? 0)} SKUs
          </span>
        </div>
        <div className="grid grid-cols-2 gap-1">
          {stockRows.map((item) => (
            <div
              key={item!.sku}
              className="flex items-center justify-between gap-1 bg-white border border-slate-200 rounded px-1.5 py-1 text-[10px] font-mono-num"
            >
              <span className="truncate text-slate-700">{item!.sku}</span>
              <span className="font-bold text-slate-900">{item!.qty}</span>
              {liveInteractive && onReplenishSku && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => onReplenishSku(item!.sku)}
                  title={t.replenishBtn}
                  className="inline-flex items-center px-1 py-0.5 rounded bg-sky-50 border border-sky-200 text-sky-700 hover:bg-sky-100 disabled:opacity-40 cursor-pointer"
                >
                  <RefreshCw className="w-2.5 h-2.5" />
                </button>
              )}
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
