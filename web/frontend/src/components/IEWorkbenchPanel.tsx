import { useCallback, useEffect, useState } from 'react';
import { Calculator, Download } from 'lucide-react';
import { apiRequest } from '../lib/api';
import { ieCopy, type IEDecision, type IETargets } from '../lib/ie';
import { scenarioDisplayName } from '../lib/i18n';
import type { Lang, ScenarioEntry } from '../lib/types';

const card = 'scada-panel rounded-xl p-4';
const field = 'flex flex-col gap-1 text-xs font-semibold text-slate-700';
const input = 'scada-input px-2.5 py-2';
const button = 'inline-flex items-center gap-2 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-semibold hover:bg-slate-50 disabled:opacity-40';

export function IEWorkbenchPanel({ lang, scenarios, demo }: {
  lang: Lang; scenarios: ScenarioEntry[]; demo?: IETargets;
}) {
  const copy = ieCopy(lang);
  const [targets, setTargets] = useState<IETargets>(demo ?? {
    scenario_id: 'railway03_slp', target_wagons_per_day: 50, target_turnaround_min: 180, shift_hours: 24,
  });
  const [result, setResult] = useState<{ report: IEDecision; targets: IETargets } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const report = result?.report;
  const capacity = report?.capacity;
  const verifiedPareto = report?.verified_pareto_envelope;
  const percent = (value: number) => value.toLocaleString(lang === 'zh' ? 'zh-CN' : 'en', {
    style: 'percent', maximumFractionDigits: 2,
  });
  const parkingRequired = report?.recommendations.some((row) => row.code === 'SITE_PARKING_REQUIRED');
  const number = (value: number | null | undefined) => value == null ? '—' : value.toLocaleString(lang === 'zh' ? 'zh-CN' : 'en', { maximumFractionDigits: 3 });
  const edit = (patch: Partial<IETargets>) => {
    setTargets((current) => ({ ...current, ...patch }));
    setResult(null);
    setError('');
  };
  const analyze = useCallback(async (inputs: IETargets, isCurrent: () => boolean = () => true) => {
    setBusy(true);
    setError('');
    setResult(null);
    try {
      const decision = await apiRequest<IEDecision>('/api/ie/analyze', null, inputs);
      if (isCurrent()) setResult({ report: decision, targets: inputs });
    } catch (err) {
      if (isCurrent()) setError(err instanceof Error ? err.message : String(err));
    } finally {
      if (isCurrent()) setBusy(false);
    }
  }, []);
  useEffect(() => {
    if (!demo) return;
    let current = true;
    void analyze(demo, () => current);
    return () => { current = false; };
  }, [demo, analyze]);

  const download = async (format: 'json' | 'markdown') => {
    if (!result) return;
    setBusy(true);
    setError('');
    try {
      const exported = await apiRequest<{ report: IEDecision; markdown: string; content_sha256: string }>(
        '/api/ie/report', null, { ...result.targets, format });
      if (exported.content_sha256 !== result.report.content_sha256) throw new Error(copy.mismatch);
      const markdown = format === 'markdown';
      const blob = new Blob([markdown ? exported.markdown : `${JSON.stringify(exported.report, null, 2)}\n`],
        { type: markdown ? 'text/markdown;charset=utf-8' : 'application/json;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `ie-decision-${result.report.scenario_id.replace(/[^\w.-]/g, '-')}.${markdown ? 'md' : 'json'}`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return <section id="ie-workbench" className="mx-auto grid max-w-[1500px] gap-4 px-4 pb-6" aria-labelledby="ie-title">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h1 id="ie-title" className="flex items-center gap-2 text-xl font-bold"><Calculator className="size-5 text-sky-700" />{copy.title}</h1>
      <div className="flex gap-2">
        <button type="button" className={button} disabled={!report || busy} onClick={() => void download('json')}><Download className="size-3.5" />{copy.exportJson}</button>
        <button type="button" className={button} disabled={!report || busy} onClick={() => void download('markdown')}><Download className="size-3.5" />{copy.exportMd}</button>
      </div>
    </div>
    <form className={card} onSubmit={(event) => { event.preventDefault(); void analyze(targets); }}>
      <fieldset disabled={busy} className="grid items-end gap-3 sm:grid-cols-2 lg:grid-cols-[2fr_1fr_1fr_1fr_auto]">
        <label className={field}>{copy.map}<select id="ie-scenario" className={input} required value={targets.scenario_id}
          onChange={(event) => edit({ scenario_id: event.target.value, fleet_candidates: undefined })}>
          {scenarios.map((map) => <option key={map.scenario_id} value={map.scenario_id}>{scenarioDisplayName(map.scenario_id, lang)} · {map.maturity ?? '—'}{['railway01', 'railway02'].includes(map.scenario_id) ? (lang === 'zh' ? ' · 仅诊断/差距审计' : ' · Diagnostic/Gap-Audit only') : ''}</option>)}
        </select></label>
        <label className={field}>{copy.wagons}<input className={input} type="number" required min={1} value={targets.target_wagons_per_day || ''}
          onChange={(event) => edit({ target_wagons_per_day: event.target.valueAsNumber })} /></label>
        <label className={field}>{copy.turnaround}<input className={input} type="number" required min="0.01" step="any" value={targets.target_turnaround_min || ''}
          onChange={(event) => edit({ target_turnaround_min: event.target.valueAsNumber })} /></label>
        <label className={field}>{copy.shift}<select className={input} value={targets.shift_hours} onChange={(event) => edit({ shift_hours: +event.target.value })}>
          {[8, 16, 24].map((hours) => <option key={hours}>{hours}</option>)}
        </select></label>
        <button type="submit" disabled={!scenarios.length} className="rounded-md bg-sky-700 px-5 py-2 font-semibold text-white hover:bg-sky-800 disabled:opacity-40">{busy ? copy.analyzing : copy.analyze}</button>
      </fieldset>
      {error && <p role="alert" className="mt-3 text-sm text-rose-800">{copy.failed} · {error}</p>}
    </form>
    {report && capacity && <>
      <div className="grid gap-4 lg:grid-cols-[1fr_2fr]">
        <article className={card}>
          <h2 className="text-sm font-bold">{copy.maturity}</h2>
          <div className="mt-2 flex items-center gap-2"><strong data-ie-maturity className="rounded bg-sky-100 px-2 py-1 text-lg text-sky-950">{report.maturity.level ?? '—'}</strong>
            {report.maturity.production_ready && <span className="text-xs font-semibold text-emerald-800">{copy.ready}</span>}
          </div>
          <dl className="mt-3 grid grid-cols-[1fr_auto] gap-1 text-xs">
            <dt>{copy.berths}</dt><dd data-ie-berths className="font-mono">{report.maturity.authored_parking_slots}</dd>
            <dt>{copy.cap}</dt><dd className="font-mono">{report.maturity.authored_fleet_cap}</dd>
          </dl>
          <ul className="mt-2 list-inside list-disc text-xs text-slate-600">{report.maturity.blockers_for_next_level.map((blocker) => <li key={blocker}>{blocker}</li>)}</ul>
        </article>
        <article className={card}>
          <h2 className="text-sm font-bold">{copy.bounds}</h2>
          <dl className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4">
            {([['U1', capacity.u1_jph], ['U2', capacity.u2_jph], ['U_tight', capacity.u_tight_jph], ['Q_max', capacity.q_max_wagons_per_shift]] as const).map(([label, value]) =>
              <div key={label} className="rounded-md bg-slate-50 p-2.5"><dt className="font-mono text-xs text-slate-600">{label}</dt><dd className="font-mono-num text-xl font-bold">{number(value)}</dd></div>)}
          </dl>
          <p className="mt-2 text-xs text-slate-600">{copy.capacityNotice}</p>
          <p className="mt-2 text-xs font-semibold text-sky-950">{capacity.q_max_wagons_per_shift == null ? copy.noWagonBound : capacity.target_feasible_upper_bound ? copy.within : copy.above} · {copy.turnaroundNotice}</p>
          {capacity.binding_choke_resource && <p className="mt-2 break-all text-xs">{copy.choke} · <code>{capacity.binding_choke_resource}</code> ({capacity.choke_class})</p>}
          {capacity.unreachable_od_pairs.length > 0 && <p className="mt-2 text-xs text-amber-900">{copy.unreachable} · {capacity.unreachable_od_pairs.map(([a, b]) => `${a} → ${b}`).join(', ')}</p>}
        </article>
      </div>
      <div className="grid items-start gap-4 xl:grid-cols-[0.8fr_1.2fr]">
        <article className={card}>
          <h2 className="mb-3 text-sm font-bold">{copy.diagnostics}</h2>
          <div className="grid gap-3">{report.bottlenecks.map(({ id, score }) => {
            const [label, action] = copy.bottlenecks[id];
            const rank = id === report.primary_bottleneck ? copy.primary : id === report.secondary_bottleneck ? copy.secondary : null;
            return <div key={id} className="grid gap-0.5">
              <div className="flex justify-between gap-2 text-xs"><label htmlFor={`ie-score-${id}`} className="font-semibold">{label}{rank && <span className="ml-2 text-[10px] font-medium text-sky-800">{rank}</span>}</label><span className="font-mono">{number(score)}</span></div>
              <meter id={`ie-score-${id}`} min={0} max={1} value={score} className="h-2 w-full" />
              <p className="text-xs text-slate-600">{action}</p>
            </div>;
          })}</div>
        </article>
        <article className={card}>
          <h2 className="mb-3 text-sm font-bold">{copy.fleetTable}</h2>
          {report.recommended_configuration && <>
            <p className="mb-2 text-xs font-semibold text-sky-900">{copy.selected} · N* = {report.recommended_configuration.fleet_size}</p>
            {report.screening_disclaimer && <p data-ie-screening-disclaimer className="mb-3 rounded-md border border-amber-200 bg-amber-50 p-3 text-sm text-amber-950">
              <strong className="mb-1 block">{copy.screeningScope}</strong>
              <span lang="en">{report.screening_disclaimer}</span>
            </p>}
          </>}
          {report.ranked_configurations.length > 0 ? <div className="overflow-x-auto"><table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 text-slate-600"><tr>{[copy.rank, copy.size, copy.mix, 'U2', 'Q_max', copy.policy, copy.evidence].map((name) => <th key={name} scope="col" className="p-2">{name}</th>)}</tr></thead>
            <tbody>{report.ranked_configurations.map((row) => {
              const status = row.evidence_status ?? 'screening_only';
              const tone = status === 'timed_simulation_verified' ? 'bg-emerald-100 text-emerald-900' : 'bg-slate-100 text-slate-700';
              return <tr key={row.fleet_size} className={`border-b border-slate-100 align-top ${row.rank === 1 ? 'bg-sky-50' : ''}`}>
                <td className="p-2">{row.rank}</td><td className="p-2 font-mono">{row.fleet_size}</td>
                <td className="p-2 font-mono">{Object.entries(row.class_mix).map(([id, n]) => <div key={id}>{id} × {n}</div>)}</td>
                <td className="p-2 font-mono">{number(row.u2_jph)}</td><td className="p-2 font-mono">{number(row.q_max_wagons_per_shift)}</td>
                <td className="p-2">{row.policy.arm_id} · {row.policy.authority_level}{row.policy.a1_mode && ` · ${row.policy.a1_mode}`}
                  <div className="break-all font-mono text-[10px] text-slate-600">{row.policy.rule_id}</div>
                  {row.policy.enable_core_sched_joint && <span className="text-sky-900">CoRe-Sched M1</span>}
                </td>
                <td className="p-2"><span data-ie-evidence-status={status} className={`inline-block rounded px-2 py-1 font-semibold ${tone}`}>{copy.evidenceStatus[status]}</span></td>
              </tr>;
            })}</tbody>
          </table></div> : <p role="status" data-ie-empty className="rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-950">
            {parkingRequired && <><code>SITE_PARKING_REQUIRED</code> · {copy.siteParking} </>}{copy.noFleet}
          </p>}
        </article>
      </div>
      {verifiedPareto && verifiedPareto.length > 0 && <section data-ie-verified-pareto className={card} aria-labelledby="ie-pareto-title">
        <h2 id="ie-pareto-title" className="text-sm font-bold">{copy.verifiedPareto}</h2>
        <p className="mb-3 mt-1 text-xs text-slate-600">{copy.paretoScope} · {copy.reliabilityNote}</p>
        <div className="overflow-x-auto"><table className="w-full text-left text-xs">
          <thead className="border-b border-slate-200 text-slate-600"><tr>{['N', copy.within3h, copy.reliability, copy.turnaroundMin, copy.vehicleDelta].map((name) =>
            <th key={name} scope="col" className="p-2">{name}</th>)}</tr></thead>
          <tbody>{verifiedPareto.map((row) => <tr key={row.fleet_size} className="border-b border-slate-100 font-mono">
            <th scope="row" className="p-2">{row.fleet_size}</th>
            <td className="p-2">{percent(row.mean_within_3h_rate)}</td>
            <td className="p-2">{percent(row.clopper_pearson_95_lb)}</td>
            <td className="p-2">{number(row.mean_turnaround_min)}</td>
            <td className="p-2">{percent(row.vehicle_count_delta_vs_n19_pct / 100)}</td>
          </tr>)}</tbody>
        </table></div>
      </section>}
      <p className="break-all rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 font-mono text-[11px] text-amber-950">{report.hardware_boundary} · actuation_enabled={String(report.actuation_enabled)} · SHA-256 {report.content_sha256}</p>
    </>}
  </section>;
}
