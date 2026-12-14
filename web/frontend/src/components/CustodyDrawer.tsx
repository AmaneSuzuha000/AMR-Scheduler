import { useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  GitBranch,
  Link2,
  PackageCheck,
  ShieldAlert,
  X,
} from 'lucide-react';
import type { Dictionary } from '../lib/i18n';
import type { CustodyProjectionData, FramePayload, GanttBar } from '../lib/types';
import { fetchPinnedProjection } from '../lib/api';

export interface CustodyTarget {
  frame: FramePayload;
  bar: GanttBar;
}

interface CustodyDrawerProps {
  t: Dictionary;
  sessionId: string | null;
  target: CustodyTarget | null;
  onClose: () => void;
}

export function CustodyDrawer({ t, sessionId, target, onClose }: CustodyDrawerProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const requestRef = useRef(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [data, setData] = useState<CustodyProjectionData | null>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (dialog?.open) {
      dialog.close();
      onClose();
    }
  }, [sessionId, onClose]);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;

    if (!target) {
      requestRef.current += 1;
      if (dialog.open) dialog.close();
      return;
    }

    if (!dialog.open) dialog.showModal();
    const attempt = ++requestRef.current;
    setLoading(true);
    setError(null);
    setData(null);

    fetchPinnedProjection<CustodyProjectionData>('custody', target.frame, {
      job_id: target.bar.job_id,
    })
      .then((res) => {
        if (attempt === requestRef.current) {
          setData(res.data);
        }
      })
      .catch((err) => {
        if (attempt === requestRef.current) {
          setError(err instanceof Error ? err.message : String(err));
        }
      })
      .finally(() => {
        if (attempt === requestRef.current) {
          setLoading(false);
        }
      });
  }, [target]);

  const pinText = target
    ? `${target.bar.job_id}${
        target.bar.carrier_id ? ` · ${t.carrierPrefix} ${target.bar.carrier_id}` : ''
      }${target.bar.bay_id ? ` · ${t.bayPrefix} ${target.bar.bay_id}` : ''} · ${
        t.revisionPrefix
      } ${target.frame.state_revision}`
    : '';

  return (
    <dialog
      id="custody"
      ref={dialogRef}
      aria-labelledby="custody-title"
      className="custody-drawer"
      onClose={() => {
        requestRef.current += 1;
        onClose();
      }}
    >
      <div className="h-full w-full flex flex-col bg-white border-l border-slate-200 shadow-2xl">
        {/* Drawer Header */}
        <div className="shrink-0 px-5 py-4 border-b border-slate-200 bg-slate-50 flex items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <PackageCheck className="w-4 h-4 text-sky-600 shrink-0" />
              <h2 id="custody-title" className="text-[14.5px] font-bold text-slate-900">
                {t.custodyTitle}
              </h2>
            </div>
            <p id="custody-pin" className="mt-1 text-[11.5px] font-mono-num font-semibold text-sky-700 break-words">
              {pinText}
            </p>
          </div>

          <form method="dialog">
            <button
              type="submit"
              autoFocus
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md text-[12px] font-medium bg-white border border-slate-300 text-slate-700 hover:border-sky-500 hover:text-sky-700 cursor-pointer"
            >
              <X className="w-3.5 h-3.5" />
              {t.close}
            </button>
          </form>
        </div>

        {/* Drawer Content */}
        <div
          id="custody-body"
          aria-live="polite"
          data-revision={target ? String(target.frame.state_revision) : undefined}
          className="flex-1 overflow-y-auto px-5 py-4 flex flex-col gap-5"
        >
          {loading && <p className="text-[12px] text-slate-500 font-mono-num">{t.loadingCustody}</p>}
          {error && (
            <div className="rounded-lg border border-rose-300 bg-rose-50 p-3 text-[12px] text-rose-800 flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-rose-600 shrink-0" />
              {error}
            </div>
          )}

          {data && (
            <>
              {/* 1. Kitting Dependencies DAG */}
              <section className="flex flex-col gap-2">
                <h3 className="text-[12px] font-bold uppercase tracking-wider text-slate-700 flex items-center gap-1.5">
                  <GitBranch className="w-3.5 h-3.5 text-sky-600" />
                  {t.kittingDependencies}
                </h3>
                <ul id="kitting-dag" className="grid gap-1.5 list-none p-0 m-0">
                  {Object.entries(data.predecessors).map(([stage, parents]) => (
                    <li
                      key={stage}
                      className="rounded-md border border-slate-200 bg-slate-50 px-3 py-1.5 text-[11.5px] font-mono-num text-slate-700 flex items-center flex-wrap gap-1.5"
                    >
                      {parents.length > 0 ? (
                        <>
                          <span className="text-slate-600">{parents.join(' + ')}</span>
                          <ArrowRight className="w-3 h-3 text-sky-600 shrink-0" />
                          <span className="text-sky-800 font-bold">{stage}</span>
                        </>
                      ) : (
                        <span className="text-sky-800 font-bold">{stage}</span>
                      )}
                    </li>
                  ))}
                </ul>
              </section>

              {/* 2. Workpiece Custody & Serial Audit */}
              <section className="flex flex-col gap-2.5">
                <h3 className="text-[12px] font-bold uppercase tracking-wider text-slate-700 flex items-center gap-1.5">
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                  {t.workpieceCustody}
                </h3>
                {data.custody.length === 0 ? (
                  <p className="text-[12px] text-slate-500">{t.noCustodyMsg}</p>
                ) : (
                  <div className="flex flex-col gap-3">
                    {data.custody.map((piece) => (
                      <div
                        key={piece.workpiece_id}
                        className="rounded-lg border border-slate-200 bg-slate-50/75 p-3 flex flex-col gap-2"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-[12.5px] font-mono-num font-bold text-slate-900">
                            {piece.workpiece_id}
                          </span>
                          <span className="px-2 py-0.5 rounded text-[10.5px] font-mono-num font-semibold bg-sky-50 border border-sky-200 text-sky-800">
                            {piece.kitting_mode}
                          </span>
                        </div>

                        <p className="text-[11.5px] font-mono-num text-slate-800 bg-white rounded px-2.5 py-1.5 border border-slate-200">
                          {`${t.assignedSerial} · ${piece.assigned_serial ?? 'N/A'} | ${t.actualSerial} · ${piece.actual_serial ?? 'N/A'}`}
                        </p>

                        {piece.rejected_serial && (
                          <p className="warning rounded-md border border-rose-300 bg-rose-50 px-2.5 py-1.5 text-[11.5px] font-mono-num font-semibold text-rose-800 flex items-center gap-2">
                            <ShieldAlert className="w-4 h-4 text-rose-600 shrink-0" />
                            {`${t.serialMismatchPrefix} ${piece.rejected_serial}`}
                          </p>
                        )}

                        {(piece.eligible_family || piece.eligible_lot) && (
                          <p className="text-[11px] font-mono-num text-indigo-800 bg-indigo-50 border border-indigo-200 rounded px-2.5 py-1">
                            {`${t.eligiblePool} · ${t.familyLabel} ${piece.eligible_family ?? t.anyLabel} · ${t.lotLabel} ${piece.eligible_lot ?? t.anyLabel}`}
                          </p>
                        )}

                        <p className="text-[11.5px] font-mono-num text-slate-700">
                          <span className="text-slate-500">{t.holderLabel} · </span>
                          <span className="text-emerald-700 font-bold">{piece.current_holder}</span>
                        </p>

                        <p className="history text-[11px] font-mono-num text-slate-500 break-words leading-relaxed">
                          {`${t.holderHistoryLabel} · ${piece.holder_history.join(' → ')}`}
                        </p>
                      </div>
                    ))}
                  </div>
                )}
              </section>

              {/* 3. 7-Stage Linked Transfer Receipts */}
              <section className="flex flex-col gap-2.5">
                <h3 className="text-[12px] font-bold uppercase tracking-wider text-slate-700 flex items-center gap-1.5">
                  <Link2 className="w-3.5 h-3.5 text-sky-600" />
                  {t.transferReceipts}
                </h3>
                {data.receipts.length === 0 ? (
                  <p className="text-[12px] text-slate-500">{t.noReceiptsMsg}</p>
                ) : (
                  <ol className="receipts relative pl-5 border-l-2 border-slate-200 flex flex-col gap-2.5 list-none m-0">
                    {data.receipts.map((receipt, index) => {
                      const parentIdx = receipt.parent_id
                        ? data.receipts.findIndex((r) => r.id === receipt.parent_id)
                        : -1;
                      const isTerminal = receipt.stage === 'DeliveryReceipt';
                      return (
                        <li
                          key={receipt.id}
                          id={`receipt-${index}`}
                          tabIndex={-1}
                          data-stage={receipt.stage}
                          data-receipt={receipt.id}
                          data-parent={receipt.parent_id ?? ''}
                          className="relative rounded-lg border border-slate-200 bg-slate-50/80 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-sky-500"
                        >
                          <span
                            className={`absolute -left-[26px] top-3 w-2.5 h-2.5 rounded-full border-2 border-white ${
                              isTerminal ? 'bg-emerald-500' : 'bg-sky-500'
                            }`}
                          />
                          <div className="flex items-center justify-between gap-2">
                            <strong className="text-[12px] font-mono-num text-slate-900">
                              {`${receipt.stage} · ${receipt.time_s.toFixed(1)} s`}
                            </strong>
                            <span className="text-[10px] font-mono-num text-slate-400">
                              #{index + 1}
                            </span>
                          </div>
                          <small className="block mt-0.5 text-[10.5px] font-mono-num text-slate-500 break-all">
                            {receipt.id}
                          </small>
                          {parentIdx >= 0 && (
                            <a
                              href={`#receipt-${parentIdx}`}
                              onClick={(e) => {
                                e.preventDefault();
                                dialogRef.current
                                  ?.querySelector<HTMLElement>(`#receipt-${parentIdx}`)
                                  ?.focus();
                              }}
                              className="inline-flex items-center gap-1 mt-1 text-[11px] font-mono-num font-medium text-sky-700 hover:text-sky-900 underline decoration-sky-400"
                            >
                              {`${t.parentReceiptPrefix} · ${data.receipts[parentIdx].stage}`}
                            </a>
                          )}
                        </li>
                      );
                    })}
                  </ol>
                )}
              </section>
            </>
          )}
        </div>
      </div>
    </dialog>
  );
}
