import { useEffect, useRef, useState } from 'react';
import { BarChart3, Lock, Scale } from 'lucide-react';
import type { Dictionary } from '../lib/i18n';
import type {
  BottleneckProjectionData,
  CapexOptionItem,
  FramePayload,
} from '../lib/types';
import { fetchPinnedProjection } from '../lib/api';

interface BottleneckPanelProps {
  t: Dictionary;
  frame: FramePayload | null;
  sessionId: string | null;
}

interface CapexSnapshot {
  revision: number;
  addedBays: string;
  addedAgvs: string;
  data: BottleneckProjectionData;
}

function fmtNum(val: number | null | undefined): string {
  return typeof val === 'number' && Number.isFinite(val) ? val.toFixed(2) : 'N/A';
}

export function BottleneckPanel({ t, frame, sessionId }: BottleneckPanelProps) {
  const [addedBays, setAddedBays] = useState('1');
  const [addedCarriers, setAddedCarriers] = useState('1');
  const [bayUnitCost, setBayUnitCost] = useState('');
  const [carrierUnitCost, setCarrierUnitCost] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [snapshot, setSnapshot] = useState<CapexSnapshot | null>(null);
  const reqRef = useRef(0);

  useEffect(() => {
    reqRef.current += 1;
    setBusy(false);
    setError(null);
    setSnapshot(null);
  }, [sessionId]);

  const handleCompare = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!frame) return;
    const attempt = ++reqRef.current;
    setBusy(true);
    setError(null);
    try {
      const filters: Record<string, string> = {};
      if (addedBays !== '') filters.added_bays = addedBays;
      if (addedCarriers !== '') filters.added_carriers = addedCarriers;
      if (bayUnitCost !== '') filters.bay_unit_cost = bayUnitCost;
      if (carrierUnitCost !== '') filters.carrier_unit_cost = carrierUnitCost;
      const result = await fetchPinnedProjection<BottleneckProjectionData>(
        'bottleneck',
        frame,
        filters,
      );
      if (attempt !== reqRef.current) return;
      setSnapshot({
        revision: result.state_revision,
        addedBays,
        addedAgvs: addedCarriers,
        data: result.data,
      });
    } catch (err) {
      if (attempt === reqRef.current) {
        setError(err instanceof Error ? err.message : String(err));
      }
    } finally {
      if (attempt === reqRef.current) {
        setBusy(false);
      }
    }
  };

  const rows: Array<{ label: string; item: CapexOptionItem | null | undefined; color: string }> =
    snapshot
      ? [
          {
            label: t.caseBaseline,
            item: snapshot.data.baseline,
            color: 'bg-slate-400',
          },
          {
            label: `${t.caseBayOption} (+${snapshot.addedBays})`,
            item: snapshot.data.comparison?.bay_addition,
            color: 'bg-emerald-500',
          },
          {
            label: `${t.caseFleetOption} (+${snapshot.addedAgvs})`,
            item: snapshot.data.comparison?.fleet_only,
            color: 'bg-sky-500',
          },
        ]
      : [];

  const maxCap = Math.max(
    1,
    ...rows.map((r) =>
      typeof r.item?.capacity === 'number' && Number.isFinite(r.item.capacity)
        ? r.item.capacity
        : 0,
    ),
  );

  return (
    <section
      id="bottleneck"
      aria-labelledby="bottleneck-title"
      className="flex flex-col gap-2 pt-0.5"
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Scale className="w-3.5 h-3.5 text-sky-600" />
          <h2
            id="bottleneck-title"
            className="text-[12px] font-bold tracking-wide text-slate-800 uppercase"
          >
            {t.bottleneckTitle}
          </h2>
        </div>
        <span className="inline-flex items-center gap-1 text-[10px] font-mono-num font-semibold px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 border border-slate-200">
          <Lock className="w-2.5 h-2.5" />
          RO
        </span>
      </div>

      <p className="text-[10.5px] text-slate-500 -mt-1">{t.readOnlyHint}</p>

      <form onSubmit={handleCompare} className="grid grid-cols-2 gap-2">
        <label className="flex flex-col gap-0.5">
          <span className="text-[10.5px] font-medium text-slate-600">{t.addedBays}</span>
          <input
            name="added_bays"
            type="number"
            aria-label={t.addedBays}
            min={1}
            max={200}
            required
            value={addedBays}
            onChange={(e) => setAddedBays(e.target.value)}
            className="scada-input px-2 py-1 text-[11.5px] font-mono-num"
          />
        </label>

        <label className="flex flex-col gap-0.5">
          <span className="text-[10.5px] font-medium text-slate-600">{t.addedAgvs}</span>
          <input
            name="added_carriers"
            type="number"
            aria-label={t.addedAgvs}
            min={1}
            max={200}
            required
            value={addedCarriers}
            onChange={(e) => setAddedCarriers(e.target.value)}
            className="scada-input px-2 py-1 text-[11.5px] font-mono-num"
          />
        </label>

        <label className="flex flex-col gap-0.5">
          <span className="text-[10.5px] font-medium text-slate-600">{t.costPerBay}</span>
          <input
            name="bay_unit_cost"
            type="number"
            aria-label={t.costPerBay}
            min={0}
            step="any"
            value={bayUnitCost}
            onChange={(e) => setBayUnitCost(e.target.value)}
            className="scada-input px-2 py-1 text-[11.5px] font-mono-num"
          />
        </label>

        <label className="flex flex-col gap-0.5">
          <span className="text-[10.5px] font-medium text-slate-600">{t.costPerAgv}</span>
          <input
            name="carrier_unit_cost"
            type="number"
            aria-label={t.costPerAgv}
            min={0}
            step="any"
            value={carrierUnitCost}
            onChange={(e) => setCarrierUnitCost(e.target.value)}
            className="scada-input px-2 py-1 text-[11.5px] font-mono-num"
          />
        </label>

        <button
          type="submit"
          disabled={busy || !frame?.state?.rf_mars}
          className="col-span-2 inline-flex items-center justify-center gap-1.5 py-1.5 px-3 rounded-md text-[11.5px] font-semibold bg-sky-50 border border-sky-300 text-sky-800 hover:bg-sky-100 disabled:opacity-40 cursor-pointer transition"
        >
          <BarChart3 className="w-3.5 h-3.5" />
          {busy ? t.comparing : t.compareAtRevision}
        </button>
      </form>

      <div
        id="capex-result"
        aria-live="polite"
        data-revision={snapshot ? String(snapshot.revision) : undefined}
        className="flex flex-col gap-2"
      >
        {error && (
          <p className="text-[11px] text-amber-900 bg-amber-50 border border-amber-300 rounded-md px-2.5 py-1.5">
            {error}
          </p>
        )}

        {snapshot && (
          <div className="rounded-lg border border-slate-200 bg-slate-50/80 p-2.5 flex flex-col gap-2">
            <div className="flex items-center justify-between gap-2 text-[10.5px] text-slate-600">
              <span className="font-mono-num text-sky-800 font-bold">
                {t.revisionPrefix} {snapshot.revision}
              </span>
              <span className="text-slate-500 truncate">{t.equivalentWagonsNote}</span>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-[11px] font-mono-num border-collapse">
                <thead>
                  <tr className="text-slate-500 border-b border-slate-200 text-left">
                    <th className="py-1 pr-1.5 font-semibold">{t.colCase}</th>
                    <th className="py-1 px-1.5 font-semibold text-right">{t.colCapacity}</th>
                    <th className="py-1 px-1.5 font-semibold text-right">{t.colChange}</th>
                    <th className="py-1 px-1.5 font-semibold">{t.colConstraint}</th>
                    <th className="py-1 pl-1.5 font-semibold text-right">{t.colCost}</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => {
                    const cap = r.item?.capacity;
                    const delta = r.item?.delta;
                    const hasCap = typeof cap === 'number' && Number.isFinite(cap);
                    const barPct = hasCap ? Math.min(100, (cap / maxCap) * 100) : 0;
                    return (
                      <tr key={r.label} className="border-b border-slate-200/70 last:border-0">
                        <td className="py-1.5 pr-1.5 text-slate-800 font-medium">
                          <div>{r.label}</div>
                          {hasCap && (
                            <div className="w-20 h-1 rounded-full bg-slate-200 mt-1 overflow-hidden">
                              <div className={`h-full rounded-full ${r.color}`} style={{ width: `${barPct}%` }} />
                            </div>
                          )}
                        </td>
                        <td className="py-1.5 px-1.5 text-right text-slate-900 font-bold">
                          {fmtNum(cap)}
                        </td>
                        <td
                          className={`py-1.5 px-1.5 text-right font-semibold ${
                            typeof delta === 'number' && delta > 0
                              ? 'text-emerald-700'
                              : 'text-slate-500'
                          }`}
                        >
                          {typeof delta === 'number' && delta > 0 ? `+${delta.toFixed(2)}` : fmtNum(delta)}
                        </td>
                        <td className="py-1.5 px-1.5 text-amber-800 font-medium">
                          {r.item?.bottleneck ?? 'N/A'}
                        </td>
                        <td className="py-1.5 pl-1.5 text-right text-slate-700">
                          {fmtNum(r.item?.cost)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <small className="text-[10.5px] text-slate-600 leading-snug pt-1 border-t border-slate-200">
              {snapshot.data.comparison
                ? `${t.bayOptionStage} · ${snapshot.data.comparison.bay_addition.stage} · ${
                    snapshot.data.bays.filter((b) => b.saturated).length
                  } ${t.saturatedBaysSuffix}`
                : (snapshot.data.unavailable_reason ?? t.estimateUnavailable)}
            </small>
          </div>
        )}
      </div>
    </section>
  );
}
