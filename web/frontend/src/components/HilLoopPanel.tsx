import { useEffect, useState } from 'react';
import { Activity, Play, ShieldCheck } from 'lucide-react';
import { apiRequest } from '../lib/api';
import type { Dictionary } from '../lib/i18n';
import type { HilAudit, HilDrill, HilStatus, HilWorkerMode } from '../lib/types';

export function HilLoopPanel({ t, initialDrill = 'nominal' }: { t: Dictionary; initialDrill?: HilDrill }) {
  const [status, setStatus] = useState<HilStatus | null>(null);
  const [result, setResult] = useState<HilAudit | null>(null);
  const [drill, setDrill] = useState<HilDrill>(initialDrill);
  const [worker, setWorker] = useState<HilWorkerMode>('thread');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<'load' | 'run' | null>(null);

  useEffect(() => {
    let cancelled = false;
    apiRequest<HilStatus>('/api/physical/hil_status')
      .then((data) => { if (!cancelled) setStatus(data); })
      .catch(() => { if (!cancelled) setError('load'); });
    return () => { cancelled = true; };
  }, []);

  const runDrill = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    setBusy(true);
    try {
      setResult(await apiRequest<HilAudit>('/api/physical/run_twin_demo', null, { drill, worker_mode: worker }));
    } catch {
      setError('run');
    } finally {
      setBusy(false);
    }
  };

  const audit = result ?? status?.latest_audit;
  const meters = (value: number | undefined) => value?.toFixed(4) ?? t.hilNotMeasured;
  const verdict = (passed: boolean) => passed ? t.hilPass : t.hilFail;
  const metrics = audit ? [
    [t.hilPoses, audit.pose_samples],
    [t.hilVdaStates, audit.vda_states_received],
    [t.hilNavFeedback, audit.nav2_feedback_received],
    [t.hilResidual, meters(audit.se2_residual_m)],
    [t.hilPickupError, meters(audit.dock_alignment_m.dock_mainline)],
    [t.hilDropoffError, meters(audit.dock_alignment_m.dock_bogie_sub_line)],
  ] : [];

  return (
    <section id="hil-loop" aria-labelledby="hil-title" className="mx-auto w-full max-w-[1440px] p-4 lg:p-6">
      <h1 id="hil-title" className="mb-4 flex items-center gap-2 text-xl font-bold text-slate-900">
        <Activity className="size-5 text-sky-600" />{t.hilTitle}
      </h1>
      <div className="mb-4 flex items-start gap-3 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-amber-950">
        <ShieldCheck className="mt-0.5 size-5 shrink-0 text-amber-700" />
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 font-mono-num text-[11px] font-bold [overflow-wrap:anywhere]">
            <span>{status?.status ?? 'HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT'}</span>
            <span className="rounded border border-amber-300 bg-white/70 px-1.5 py-0.5">actuation_enabled = false</span>
          </div>
          <p className="mt-1 text-[12px]">{t.hilScope}</p>
        </div>
      </div>

      <form onSubmit={runDrill} className="scada-panel mb-4 flex flex-wrap items-end gap-3 rounded-xl p-4">
        <label className="flex min-w-52 flex-col gap-1 font-medium text-slate-700">
          {t.hilDrill}
          <select aria-label={t.hilDrill} value={drill} onChange={(event) => setDrill(event.target.value as HilDrill)}
            disabled={busy || !status} className="scada-input px-2.5 py-2">
            {(status?.drills ?? ['nominal' as const]).map((value) => <option key={value} value={value}>{t.hilDrills[value]}</option>)}
          </select>
        </label>
        <label className="flex min-w-36 flex-col gap-1 font-medium text-slate-700">
          {t.hilWorker}
          <select aria-label={t.hilWorker} value={worker} onChange={(event) => setWorker(event.target.value as HilWorkerMode)}
            disabled={busy} className="scada-input px-2.5 py-2">
            <option value="thread">{t.hilWorkers.thread}</option>
            <option value="subprocess">{t.hilWorkers.subprocess}</option>
          </select>
        </label>
        <button type="submit" disabled={busy || !status}
          className="inline-flex items-center gap-2 rounded-lg bg-sky-700 px-4 py-2 font-semibold text-white hover:bg-sky-600 disabled:opacity-40">
          <Play className="size-4" />{busy ? t.hilRunning : t.hilRun}
        </button>
        {error && <p role="alert" className="w-full text-rose-700">{error === 'load' ? t.hilLoadError : t.hilRunError}</p>}
      </form>

      <section className="scada-panel rounded-xl p-4" aria-labelledby="hil-live-heading" aria-busy={busy}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="hil-live-heading" className="text-sm font-bold text-slate-900">{t.hilLatest}</h2>
          {audit && <span id="hil-verdict" role="status" className={`rounded-md px-2.5 py-1 text-[11px] font-bold ${
            audit.verdict === 'passed' ? 'bg-emerald-50 text-emerald-800' : 'bg-rose-50 text-rose-800'}`}>
            {t.hilDrills[audit.drill]} · {verdict(audit.verdict === 'passed')}
          </span>}
        </div>
        {audit ? <>
          <dl className="my-3 grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">
            {metrics.map(([label, value]) => <div key={label} className="rounded-lg border border-slate-200 bg-slate-50 p-3">
              <dt className="text-[11px] text-slate-600">{label}</dt>
              <dd className="mt-1 font-mono-num text-lg font-bold text-slate-900">{value}</dd>
            </div>)}
          </dl>
          <div className="grid gap-3 md:grid-cols-2">
            <dl className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-2 rounded-lg border border-slate-200 p-3 text-[12px]">
              <dt>{t.hilCustody}</dt><dd className="text-right font-semibold">{audit.wms_custody_status ? t.hilCustodyStates[audit.wms_custody_status] : t.hilNotMeasured}</dd>
              <dt>{t.hilReceipts}</dt><dd className="text-right font-mono-num">{audit.wms_transactions.length}</dd>
              <dt>{t.hilMovements}</dt><dd className="text-right font-mono-num">{audit.wms_inventory_movements.length}</dd>
            </dl>
            <dl className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-2 rounded-lg border border-slate-200 p-3 text-[12px]">
              <dt>{t.hilFaultLatches}</dt><dd className="text-right font-semibold">{audit.fault_latches.map((fault) => t.hilFaults[fault]).join(', ') || t.hilNoFaults}</dd>
              <dt>{t.hilLeaseStatus}</dt><dd className="text-right font-semibold">{audit.leases_preserved == null ? t.hilNotApplicable : audit.leases_preserved ? t.hilPreserved : t.hilNotPreserved}</dd>
              <dt>{t.hilHeldLeases}</dt><dd className="text-right font-mono-num">{Object.keys(audit.corridor_holds).length}</dd>
            </dl>
          </div>
        </> : <p className="mt-2 text-slate-600">{t.hilNoRun}</p>}
      </section>

      {status?.baseline && <section className="scada-panel mt-4 rounded-xl p-4" aria-labelledby="hil-baseline-heading">
        <h2 id="hil-baseline-heading" className="text-sm font-bold text-slate-900">{t.hilBaseline}</h2>
        <p className="mt-1 text-[12px] text-slate-600">
          {t.hilDrills[status.baseline.drill]} · {verdict(status.baseline.passed)} · {t.hilPoses} {status.baseline.pose_samples} · {t.hilResidual} {meters(status.baseline.se2_residual_m)}
        </p>
      </section>}
    </section>
  );
}
