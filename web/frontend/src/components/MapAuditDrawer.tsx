import { useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  FileJson,
  ShieldAlert,
  ShieldCheck,
  Upload,
  X,
} from 'lucide-react';
import { apiRequest } from '../lib/api';
import type { Dictionary } from '../lib/i18n';
import type { LayoutVariant, SixGraphAuditReport } from '../lib/types';

interface MapAuditDrawerProps {
  t: Dictionary;
  open: boolean;
  layoutId: string;
  layoutVariant?: LayoutVariant;
  fleetSize: number;
  onClose: () => void;
}

export function MapAuditDrawer({
  t,
  open,
  layoutId,
  layoutVariant,
  fleetSize,
  onClose,
}: MapAuditDrawerProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [report, setReport] = useState<SixGraphAuditReport | null>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (!open) {
      if (dialog.open) dialog.close();
      return;
    }
    if (!dialog.open) dialog.showModal();
    let cancelled = false;
    setLoading(true);
    setError(null);
    apiRequest<SixGraphAuditReport>('/api/map/validate', {
      layout: layoutId,
      layout_variant: layoutVariant,
      fleet_size: fleetSize,
    })
      .then((res) => {
        if (!cancelled) setReport(res);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, layoutId, layoutVariant, fleetSize]);

  const handleUploadBundle = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;
    setLoading(true);
    setError(null);
    try {
      const text = await file.text();
      const bundle = JSON.parse(text) as Record<string, unknown>;
      const res = await apiRequest<SixGraphAuditReport>(
        '/api/map/validate',
        { fleet_size: fleetSize, scenario_id: file.name.replace(/\.json$/i, '') },
        bundle,
      );
      setReport(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const classEntries = Object.entries(report?.summary.per_class_feasibility ?? {});

  return (
    <dialog
      id="map-audit-drawer"
      ref={dialogRef}
      aria-labelledby="map-audit-title"
      className="custody-drawer"
      onClose={onClose}
    >
      <div className="h-full w-full flex flex-col bg-white border-l border-slate-200 shadow-2xl">
        <div className="shrink-0 px-5 py-4 border-b border-slate-200 bg-slate-50 flex items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <FileJson className="w-4 h-4 text-sky-600 shrink-0" />
              <h2 id="map-audit-title" className="text-[14.5px] font-bold text-slate-900">
                {t.mapAuditTitle}
              </h2>
            </div>
            {report && (
              <p className="mt-1 text-[11px] font-mono-num text-slate-600 break-words">
                {`${report.scenario_id} · ${t.assetOriginLabel}: ${report.asset_origin}${
                  report.asset_sha256 ? ` · ${report.asset_sha256.slice(0, 12)}` : ''
                }`}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md text-[12px] font-medium bg-white border border-slate-300 text-slate-700 hover:border-sky-500 hover:text-sky-700 cursor-pointer"
          >
            <X className="w-3.5 h-3.5" />
            {t.close}
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-5 py-4 flex flex-col gap-4">
          <div className="flex items-center justify-between gap-2">
            <span
              id="map-audit-verdict"
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-[11.5px] font-mono-num font-semibold ${
                report?.valid
                  ? 'border-emerald-300 bg-emerald-50 text-emerald-800'
                  : 'border-rose-300 bg-rose-50 text-rose-800'
              }`}
            >
              {report?.valid ? <ShieldCheck className="w-3.5 h-3.5" /> : <ShieldAlert className="w-3.5 h-3.5" />}
              {loading ? '...' : report?.valid ? 'VALID (G1–G6)' : 'INVALID'}
            </span>

            <label className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-[11.5px] font-medium bg-sky-50 border border-sky-300 text-sky-800 hover:bg-sky-100 cursor-pointer">
              <Upload className="w-3.5 h-3.5" />
              <span>{t.uploadBundleBtn}</span>
              <input
                ref={fileInputRef}
                id="map-bundle-upload"
                type="file"
                accept=".json,application/json"
                className="hidden"
                onChange={handleUploadBundle}
              />
            </label>
          </div>

          {error && (
            <div className="rounded-lg border border-rose-300 bg-rose-50 p-3 text-[12px] text-rose-800 flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-rose-600 shrink-0" />
              {error}
            </div>
          )}

          {report && (
            <>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11.5px] font-mono-num">
                <div className="rounded-md border border-slate-200 bg-slate-50 p-2">
                  <div className="text-[10px] text-slate-500">{t.nodesUnit} / Edges</div>
                  <div className="font-bold text-slate-900">
                    {report.summary.node_count} / {report.summary.edge_count}
                  </div>
                </div>
                <div className="rounded-md border border-slate-200 bg-slate-50 p-2">
                  <div className="text-[10px] text-slate-500">{t.headwayCorridor}</div>
                  <div className="font-bold text-sky-800">{report.summary.headway_corridor_count}</div>
                </div>
                <div className="rounded-md border border-slate-200 bg-slate-50 p-2">
                  <div className="text-[10px] text-slate-500">{t.exclusiveLocks}</div>
                  <div className="font-bold text-amber-700">{report.summary.exclusive_lock_count}</div>
                </div>
                <div className="rounded-md border border-slate-200 bg-slate-50 p-2">
                  <div className="text-[10px] text-slate-500">Well-formed</div>
                  <div className="font-bold text-slate-900">{report.summary.well_formed ? 'PASS' : 'WARN'}</div>
                </div>
              </div>

              {/* Per-class clearance */}
              <section className="flex flex-col gap-1.5">
                <h3 className="text-[12px] font-bold uppercase tracking-wider text-slate-700">
                  {t.clearanceTableTitle}
                </h3>
                {classEntries.length === 0 ? (
                  <p className="text-[11.5px] text-slate-500">N/A (legacy topology only)</p>
                ) : (
                  <div className="overflow-x-auto rounded-lg border border-slate-200">
                    <table className="w-full text-left text-[11.5px] font-mono-num border-collapse">
                      <thead className="bg-slate-50 text-slate-600 border-b border-slate-200">
                        <tr>
                          <th className="px-2.5 py-1.5 font-semibold">Class</th>
                          <th className="px-2.5 py-1.5 font-semibold">Reachable Docks</th>
                          <th className="px-2.5 py-1.5 font-semibold">Missing</th>
                          <th className="px-2.5 py-1.5 font-semibold">Status</th>
                        </tr>
                      </thead>
                      <tbody>
                        {classEntries.map(([cls, info]) => (
                          <tr key={cls} className="border-b border-slate-100 last:border-b-0">
                            <td className="px-2.5 py-1.5 font-semibold text-slate-800">{cls}</td>
                            <td className="px-2.5 py-1.5 text-slate-600">
                              {info.reachable_docks} / {info.total_docks}
                            </td>
                            <td className="px-2.5 py-1.5 text-slate-600">
                              {info.missing_docks?.length ? info.missing_docks.join(', ') : 'None'}
                            </td>
                            <td className="px-2.5 py-1.5">
                              <span
                                className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-semibold ${
                                  info.feasible_all_docks
                                    ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                                    : 'bg-rose-50 text-rose-700 border border-rose-200'
                                }`}
                              >
                                {info.feasible_all_docks ? <CheckCircle2 className="w-3 h-3" /> : <AlertTriangle className="w-3 h-3" />}
                                {info.feasible_all_docks ? 'PASS' : 'RESTRICTED'}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>

              {/* Parking audit */}
              <section className="rounded-lg border border-slate-200 bg-slate-50 p-3 flex flex-col gap-1">
                <h3 className="text-[12px] font-bold uppercase tracking-wider text-slate-700">
                  {t.parkingAuditTitle}
                </h3>
                <p className="text-[11.5px] font-mono-num text-slate-700">
                  {`Authored: ${report.summary.parking_audit.authored_berths} · Requested fleet: ${
                    report.summary.parking_audit.requested_fleet ?? '-'
                  } · Overflow apron: ${report.summary.parking_audit.overflow_vehicles} · Duplicate xy: ${
                    report.summary.parking_audit.duplicate_coordinates
                  }`}
                </p>
              </section>

              {report.errors.length > 0 && (
                <section className="flex flex-col gap-1">
                  <h3 className="text-[12px] font-bold text-rose-800">Errors ({report.errors.length})</h3>
                  {report.errors.map((msg, i) => (
                    <div key={i} className="rounded border border-rose-300 bg-rose-50 px-2.5 py-1.5 text-[11px] font-mono-num text-rose-800">
                      {msg}
                    </div>
                  ))}
                </section>
              )}

              {report.warnings.length > 0 && (
                <section className="flex flex-col gap-1">
                  <h3 className="text-[12px] font-bold text-amber-800">Warnings ({report.warnings.length})</h3>
                  {report.warnings.map((msg, i) => (
                    <div key={i} className="rounded border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-[11px] font-mono-num text-amber-900">
                      {msg}
                    </div>
                  ))}
                </section>
              )}
            </>
          )}
        </div>
      </div>
    </dialog>
  );
}
