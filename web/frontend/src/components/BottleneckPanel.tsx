import { useEffect, useRef, useState } from 'react';
import { BarChart3, Lock, Scale, Workflow } from 'lucide-react';
import type { Dictionary } from '../lib/i18n';
import type {
  BottleneckProjectionData,
  CapexOptionItem,
  CodesignAnalysis,
  LayoutVariant,
  FramePayload,
} from '../lib/types';
import { CODESIGN_LEVELS } from '../lib/types';
import { apiRequest, fetchPinnedProjection } from '../lib/api';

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

interface CodesignStudioProps {
  t: Dictionary;
  fleetSize: number;
  initialVariant: LayoutVariant;
  onApply: (level: LayoutVariant) => void;
}

export function CodesignStudio({ t, fleetSize, initialVariant, onApply }: CodesignStudioProps) {
  const [selected, setSelected] = useState(initialVariant);
  const [data, setData] = useState<CodesignAnalysis | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    apiRequest<CodesignAnalysis>('/api/codesign/analyze', { fleet_size: fleetSize })
      .then((result) => { if (!cancelled) setData(result); })
      .catch(() => { if (!cancelled) setFailed(true); });
    return () => { cancelled = true; };
  }, [fleetSize]);

  const peak = Math.max(1, ...Object.values(data?.levels ?? {}).map((row) => row.cut_capacity_ceiling_jobs_per_h ?? 0));
  const study = data?.empirical_w1;
  const portfolio = data?.capex;
  const measuredFrontier = portfolio?.source === 'empirical_w1';
  const panel = 'scada-panel rounded-xl p-4 min-w-0';
  const heading = 'text-[13px] font-bold text-slate-800';
  const tableHeader = 'border-b border-slate-200 text-left text-[11px] text-slate-600 [&>th]:px-2 [&>th]:py-2';
  const tableRow = 'border-b border-slate-100 last:border-0 [&>td]:px-2 [&>td]:py-2.5';

  return (
    <section id="codesign-studio" aria-labelledby="codesign-title" className="mx-auto w-full max-w-[1440px] p-4 lg:p-6">
      <header className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 id="codesign-title" className="flex items-center gap-2 text-xl font-bold text-slate-900">
            <Workflow className="size-5 text-sky-600" />{t.codesignStudio}
          </h1>
          <p className="mt-1 text-[12px] text-slate-600">{t.whatIfHint}</p>
        </div>
        <button type="button" disabled={!data} onClick={() => onApply(selected)}
          className="rounded-lg bg-sky-700 px-4 py-2 font-semibold text-white hover:bg-sky-600 disabled:opacity-40">
          {t.applyWhatIf}
        </button>
      </header>
      {!data && <p role={failed ? 'alert' : 'status'}>{failed ? t.codesignLoadFailed : t.codesignLoading}</p>}
      {data && (
        <div className="grid gap-4 xl:grid-cols-[minmax(0,1.65fr)_minmax(0,1fr)]">
          <section className={panel} aria-labelledby="structural-heading">
            <div className="mb-2 flex flex-wrap items-baseline justify-between gap-1">
              <h2 id="structural-heading" className={heading}>{t.analyticalBounds}</h2>
              <span className="text-[11px] text-slate-600">{t.analyticalFleetNote} · {data.fleet_size}</span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-[12px] tabular-nums" aria-labelledby="structural-heading">
                <thead><tr className={tableHeader}>
                  {[t.layoutLabel, t.cutCapacity, t.cycleRank, t.bridgeCount, t.safeWaitNodes, t.sixGraphErrors]
                    .map((label) => <th key={label} scope="col">{label}</th>)}
                </tr></thead>
                <tbody>{CODESIGN_LEVELS.map((level) => {
                  const row = data.levels[level];
                  return <tr key={level} className={`${tableRow} ${selected === level ? 'bg-sky-50' : 'hover:bg-slate-50'}`}>
                    <td>
                      <button type="button" aria-pressed={selected === level} onClick={() => setSelected(level)}
                        className="rounded text-left font-semibold text-sky-800 hover:underline">
                        {t.layoutNames[level]}
                        <span className="block font-mono-num text-[10px] font-normal text-slate-600">{level}</span>
                      </button>
                    </td>
                    <td className="min-w-30 font-semibold">{fmtNum(row.cut_capacity_ceiling_jobs_per_h)}
                      <div className="mt-1.5 h-1.5 w-full max-w-40 overflow-hidden rounded-full bg-slate-200" aria-hidden="true">
                        <div className="h-full rounded-full bg-sky-600"
                          style={{ width: `${(row.cut_capacity_ceiling_jobs_per_h ?? 0) / peak * 100}%` }} />
                      </div>
                    </td>
                    <td>{row.cycle_rank}</td><td>{row.bridges.length}</td><td>{row.safe_wait_nodes}</td>
                    <td className={row.validator_valid ? 'font-semibold text-emerald-700' : 'font-semibold text-rose-700'}>
                      {row.validator_errors.length}
                    </td>
                  </tr>;
                })}</tbody>
              </table>
            </div>
          </section>
          <section className={panel} aria-labelledby="chokes-heading">
            <h2 id="chokes-heading" className={heading}>{t.topChokes} · {t.layoutNames[selected]}</h2>
            <table className="mt-2 w-full text-[11px] tabular-nums" aria-labelledby="chokes-heading">
              <thead><tr className={tableHeader}><th scope="col">{t.resourceLabel}</th><th scope="col">{t.cutCapacity}</th></tr></thead>
              <tbody>{data.levels[selected].top_chokes.map((choke) => (
                <tr key={choke.resource} className={tableRow}>
                  <td className="font-mono-num [overflow-wrap:anywhere]">{choke.resource}</td>
                  <td className="whitespace-nowrap font-semibold">{fmtNum(choke.mu_jobs_per_hour)}</td>
                </tr>
              ))}</tbody>
            </table>
            {data.levels[selected].validator_errors.length > 0 && <ul className="mt-2 list-inside list-disc text-rose-700">
              {data.levels[selected].validator_errors.map((error) => <li key={error}>{error}</li>)}
            </ul>}
          </section>
          <section className={panel} aria-labelledby="w1-heading">
            <h2 id="w1-heading" className={heading}>{t.w1Evidence}</h2>
            {study ? <>
              <p className="mt-1 text-[11px] text-slate-600">
                {study.planner} · {t.w1Saturated} {study.saturated_fleet_size} · {t.w1SeedCount} {study.seeds.length} · {t.w1Production} {study.production_regime}
              </p>
              <div className="overflow-x-auto">
                <table className="mt-1 w-full text-[12px] tabular-nums" aria-labelledby="w1-heading">
                  <thead><tr className={tableHeader}>
                    {[t.layoutLabel, t.throughputJobs, t.travelingAgvs, t.arrival3h, t.disassembly3h]
                      .map((label) => <th key={label} scope="col">{label}</th>)}
                  </tr></thead>
                  <tbody>{CODESIGN_LEVELS.map((level) => {
                    const row = study.levels[level];
                    if (!row) return null;
                    return <tr key={level} className={tableRow}>
                      <td className="font-semibold">{t.layoutNames[level]}</td><td>{fmtNum(row.jobs_per_hour)}</td>
                      <td>{fmtNum(row.mean_traveling)} / {fmtNum(row.peak_traveling)}</td>
                      <td>{(row.within_3h_from_arrival_ratio * 100).toFixed(1)}%</td>
                      <td>{(row.within_3h_from_disassembly_ratio * 100).toFixed(1)}%</td>
                    </tr>;
                  })}</tbody>
                </table>
              </div>
            </> : <p className="mt-2 text-slate-600">{t.w1Unavailable}</p>}
          </section>
          {portfolio && <section className={panel} aria-labelledby="frontier-heading">
            <h2 id="frontier-heading" className={heading}>{t.capexFrontier}</h2>
            <p className="mt-1 text-[11px] text-slate-600">
              {measuredFrontier ? t.w1Evidence : t.analyticalBounds} · {t.capexScenarioCost}
              {portfolio.capex_budget !== undefined && ` · ${portfolio.capex_budget}`}
            </p>
            <div className="overflow-x-auto">
              <table className="mt-1 w-full text-[11px] tabular-nums" aria-labelledby="frontier-heading">
                <thead><tr className={tableHeader}>
                  {[t.capexInvestment, t.colCost, ...(measuredFrontier ? [t.capexJobsDelta, t.capexTravelDelta, t.capexWaitDelta] : [t.cutCapacity])]
                    .map((label) => <th key={label} scope="col">{label}</th>)}
                </tr></thead>
                <tbody>{portfolio.options.filter((row) => row.pareto_optimal).map((row) => (
                  <tr key={row.investment} className={tableRow}>
                    <td className="font-semibold">{row.investment in t.layoutNames
                      ? t.layoutNames[row.investment as LayoutVariant]
                      : t.capexPackages[row.investment as keyof typeof t.capexPackages]}</td>
                    <td>{fmtNum(row.cost)}</td>
                    {measuredFrontier ? <>
                      <td>{fmtNum(row.delta_jobs_per_hour)}</td><td>{fmtNum(row.delta_mean_traveling)}</td>
                      <td>{fmtNum(row.delta_wait_share === undefined ? undefined : row.delta_wait_share * 100)}</td>
                    </> : <td>{fmtNum(row.cut_capacity_ceiling_jobs_per_h)}</td>}
                  </tr>
                ))}</tbody>
              </table>
            </div>
          </section>}
        </div>
      )}
    </section>
  );
}
