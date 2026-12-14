import { useEffect, useMemo, useState } from 'react';
import { Calculator, FileJson, MapPinned, Route, ShieldCheck } from 'lucide-react';
import { ApiError, apiRequest } from '../lib/api';
import { scenarioDisplayName, type Dictionary } from '../lib/i18n';
import type {
  ABResult, CapacityResult, ChainingMode, CustomMapInspection, CustomMapTier,
  FixedAuthority, Lang, MapGeometry, ScenarioEntry, ScenarioTier, XY,
} from '../lib/types';

type Copy = Dictionary['maps'];
type MapOptions = { copy: Copy; mapId: string };
const card = 'rounded-xl border border-slate-200 bg-white p-4 shadow-sm';
const input = 'scada-input min-w-0 rounded-md px-2.5 py-1.5 text-xs';
const primary = 'rounded-md bg-sky-700 px-3 py-2 text-xs font-semibold text-white hover:bg-sky-800 disabled:opacity-45';
const secondary = 'rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-sky-50 disabled:opacity-45';
const muted = 'text-xs leading-relaxed text-slate-600';
const field = 'grid min-w-0 gap-1 text-xs font-medium text-slate-700';
const HIL_BOUNDARY = 'HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT';
const errorText = (error: unknown) => error instanceof Error ? error.message : String(error);
const number = (value: number | null | undefined, digits = 1) => value == null ? '—' : value.toFixed(digits);

function Diagnostics({ copy, result }: { copy: Copy; result: CustomMapInspection }) {
  const productionOnly = result.missing_for_production.filter((gap) => !result.missing_for_fleet.includes(gap));
  return <div id="map-registration-result" role="status" className="grid gap-1.5 rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs">
    <div className="flex items-center gap-2 font-semibold">
      <span className={result.accepted ? 'text-emerald-800' : 'text-amber-900'}>{result.accepted ? copy.accepted : copy.rejected}</span>
      {result.maturity && <span className="rounded bg-white px-1.5 py-0.5 font-mono ring-1 ring-slate-200">{result.maturity}</span>}
    </div>
    <p><strong>{copy.od}</strong> · {result.unreachable_od_pairs.map(([a, b]) => `${a} → ${b}`).join(', ') || copy.none}</p>
    <details open={result.missing_for_fleet.length > 0} className="text-amber-900">
      <summary className="cursor-pointer font-semibold">{copy.missingSafety} · {result.missing_for_fleet.length}</summary>
      <ul className="max-h-28 overflow-auto break-all pl-4 font-mono">{result.missing_for_fleet.map((gap) => <li key={gap}>{gap}</li>)}</ul>
    </details>
    <details open={!result.accepted}>
      <summary className="cursor-pointer font-semibold">{copy.missingProduction} · {productionOnly.length}</summary>
      <ul className="max-h-24 overflow-auto break-all pl-4 font-mono">{productionOnly.map((gap) => <li key={gap}>{gap}</li>)}</ul>
    </details>
    {result.validation_errors.length > 0 && <ul className="max-h-28 overflow-auto text-amber-900">
      {result.validation_errors.map((error) => <li key={error}>{error}</li>)}
    </ul>}
  </div>;
}

function MapImport({ copy, mapId, maps, onSelect, onRegistryChange }: MapOptions & {
  maps: ScenarioEntry[]; onSelect: (id: string) => void; onRegistryChange: () => Promise<void>;
}) {
  const [tier, setTier] = useState<CustomMapTier>('NAVIGATION_MAP');
  const [json, setJson] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState<CustomMapInspection | null>(null);

  const loadTemplate = async (target: CustomMapTier) => {
    setBusy(true);
    setError('');
    try {
      const { templates } = await apiRequest<{ templates: Record<string, { declared_tier: CustomMapTier }> }>('/api/maps/templates');
      setJson(JSON.stringify(Object.values(templates).find((item) => item.declared_tier === target), null, 2));
      setTier(target);
      setResult(null);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  const register = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError('');
    setResult(null);
    setBusy(true);
    try {
      const payload: unknown = JSON.parse(json);
      const response = await apiRequest<CustomMapInspection>('/api/maps/register', null, { payload, declared_tier: tier });
      setResult(response);
      await onRegistryChange();
    } catch (err) {
      if (err instanceof ApiError && err.detail && typeof err.detail === 'object' && 'missing_for_fleet' in err.detail) {
        setResult(err.detail as CustomMapInspection);
      } else setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  const remove = async (id: string) => {
    if (!window.confirm(`${copy.confirmDelete}\n${id}`)) return;
    setBusy(true);
    setError('');
    try {
      await apiRequest(`/api/maps/custom/${encodeURIComponent(id.slice('custom:'.length))}`, null, undefined, 'DELETE');
      if (id === mapId) onSelect('MAP01_v2');
      if (result?.map_id === id) setResult(null);
      await onRegistryChange();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return <section className={card} aria-labelledby="map-import-title">
    <h2 id="map-import-title" className="flex items-center gap-2 text-sm font-bold"><FileJson className="size-4 text-sky-700" />{copy.importTitle}</h2>
    <p className={`mt-1 ${muted}`}>{copy.importHint}</p>
    <form className="mt-3 grid gap-2" onSubmit={register}>
      <label className={field}>{copy.tier}
        <select className={input} value={tier} onChange={(event) => setTier(event.target.value as CustomMapTier)}>
          {(Object.entries(copy.customTiers) as [CustomMapTier, string][]).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
      </label>
      <div className="flex flex-wrap gap-1.5">
        <button type="button" className={secondary} disabled={busy} onClick={() => void loadTemplate('NAVIGATION_MAP')}>{copy.navTemplate}</button>
        <button type="button" className={secondary} disabled={busy} onClick={() => void loadTemplate('FLEET_MAP')}>{copy.fleetTemplate}</button>
      </div>
      <label className={field}>{copy.json}
        <textarea className={`${input} h-24 resize-y font-mono leading-relaxed`} required spellCheck={false} value={json}
          placeholder={'{ "scenario_id": "...", "nodes": [], "edges": [] }'} onChange={(event) => setJson(event.target.value)} />
      </label>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <label className="inline-flex cursor-pointer rounded-md border border-slate-200 px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-sky-50 focus-within:ring-2 focus-within:ring-sky-500">
          {copy.upload}
          <input type="file" accept=".json,application/json" className="sr-only" onChange={async (event) => {
            const file = event.currentTarget.files?.[0];
            event.currentTarget.value = '';
            if (!file) return;
            try { setJson((await file.text()).replace(/^\uFEFF/, '')); setError(''); setResult(null); }
            catch (err) { setError(errorText(err)); }
          }} />
        </label>
        <button className={primary} type="submit" disabled={busy || !json.trim()}>{busy ? copy.loading : copy.register}</button>
      </div>
    </form>
    {error && <p role="alert" className="mt-2 text-xs text-rose-800">{error}</p>}
    {result && <div className="mt-2"><Diagnostics copy={copy} result={result} /></div>}
    <div className="mt-3 border-t border-slate-200 pt-2.5">
      <h3 className="text-xs font-bold text-slate-700">{copy.registered}</h3>
      {maps.length === 0 ? <p className={`mt-1 ${muted}`}>{copy.emptyRegistry}</p> : <ul className="mt-2 grid gap-1.5">
        {maps.map((map) => <li key={map.scenario_id} className="flex flex-wrap items-center gap-2 rounded-md bg-slate-50 px-2 py-1.5 text-xs">
          <span className="mr-auto min-w-0 break-all font-mono font-semibold text-slate-800">{map.scenario_id}</span>
          <span className="font-mono text-sky-800">{map.maturity}</span>
          <button type="button" className={secondary} disabled={busy || mapId === map.scenario_id} onClick={() => onSelect(map.scenario_id)}>{copy.useMap}</button>
          <button type="button" className={`${secondary} text-rose-800`} disabled={busy} onClick={() => void remove(map.scenario_id)}>{copy.deleteMap}</button>
        </li>)}
      </ul>}
    </div>
  </section>;
}

function CapacityCalculator({ copy, mapId, fleetSize, authority, fleetReady }: MapOptions & {
  fleetSize: number; authority: FixedAuthority; fleetReady: boolean;
}) {
  const [fleet, setFleet] = useState(Number.isFinite(fleetSize) && fleetSize > 0 ? fleetSize : 20);
  const [hours, setHours] = useState(8);
  const [jobs, setJobs] = useState('');
  const [level, setLevel] = useState<FixedAuthority>(fleetReady ? authority : 'A0_FIXED_STRICT');
  const [policy, setPolicy] = useState<ChainingMode>('continuous_chaining');
  const [data, setData] = useState<CapacityResult | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setBusy(true);
    setError('');
    setData(null);
    try {
      setData(await apiRequest<CapacityResult>(`/api/maps/${encodeURIComponent(mapId)}/capacity`, null, {
        fleet_size: fleet, shift_hours: hours, jobs_per_wagon: jobs ? Number(jobs) : null,
        authority_level: level, chaining_mode: policy,
      }));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  const contract = data?.applicability_contract;
  const daily = data?.daily_wagon_feasibility;
  return <section className={card} aria-labelledby="capacity-title">
    <h2 id="capacity-title" className="flex items-center gap-2 text-sm font-bold"><Calculator className="size-4 text-sky-700" />{copy.capacity} <span className="font-mono font-medium text-slate-500">U1 / U2</span></h2>
    <p className={`mt-1 ${muted}`}>{copy.capHint}</p>
    <form onSubmit={submit} onChange={() => setData(null)} className="mt-3 grid grid-cols-2 gap-2">
      <fieldset disabled={busy} className="contents">
        <div className={field}><label htmlFor="cap-authority">{copy.authority}</label>
          <select id="cap-authority" className={input} value={level} onChange={(event) => setLevel(event.target.value as FixedAuthority)}>
            <option value="A0_FIXED_STRICT">{copy.authorityNames.A0_FIXED_STRICT}</option>
            <option value="A1_FIXED_TRAFFIC_ORG" disabled={!fleetReady}>{copy.authorityNames.A1_FIXED_TRAFFIC_ORG}</option>
          </select>
        </div>
        <div className={field}><label htmlFor="cap-policy">{copy.policy}</label>
          <select id="cap-policy" className={input} value={policy} onChange={(event) => setPolicy(event.target.value as ChainingMode)}>
            {Object.entries(copy.policies).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </div>
        <div className={field}><label htmlFor="cap-fleet">{copy.fleet}</label><input id="cap-fleet" className={input} type="number" min={1} max={200} required value={Number.isNaN(fleet) ? '' : fleet} onChange={(event) => setFleet(event.target.valueAsNumber)} /></div>
        <div className={field}><label htmlFor="cap-hours">{copy.hours}</label><select id="cap-hours" className={input} value={hours} onChange={(event) => setHours(Number(event.target.value))}>
          {[8, 16, 24].map((hour) => <option key={hour}>{hour}</option>)}
        </select></div>
        <div className={field}><label htmlFor="cap-jobs">{copy.jobsPerWagon}</label><input id="cap-jobs" className={input} type="number" min={0.000001} max={1000000} step="any" placeholder={copy.autoQ} value={jobs} onChange={(event) => setJobs(event.target.value)} /></div>
        <button type="submit" className={`${primary} self-end`} disabled={!mapId || busy}>{busy ? copy.loading : copy.compute}</button>
      </fieldset>
    </form>
    {error && <p role="alert" className="mt-2 text-xs text-rose-800">{error}</p>}
    {data && daily && contract && <div id="capacity-result" className="mt-3 grid gap-2 border-t border-slate-200 pt-3 text-xs" aria-live="polite">
      <div className="grid grid-cols-3 gap-1.5">
        {([['U1', data.U1, copy.u1], ['U2', data.U2, copy.u2], ['Qmax', daily.q_max, copy.daily]] as const).map(([label, value, detail]) => <div className="rounded-lg border border-slate-200 bg-slate-50 p-2" key={label}>
          <div className="font-mono text-[10px] font-bold text-sky-800">{label}</div>
          <div data-metric={label} className="mt-0.5 font-mono text-xl font-bold tracking-tight text-slate-900">{number(value, label === 'Qmax' ? 0 : 1)}</div>
          <div className="text-[10px] text-slate-600">{detail}</div>
        </div>)}
      </div>
      <p className="text-slate-600"><strong>{copy.choke}</strong> · <code>{data.binding_choke ?? '—'}</code></p>
      <dl className="grid grid-cols-[1fr_auto] gap-1 rounded-md bg-slate-50 p-2">
        {(Object.entries(data.bounds) as [ChainingMode, CapacityResult][]).map(([key, bound]) => <div key={key} className="contents">
          <dt>{copy.policies[key]}</dt><dd className="font-mono">{bound.feasible ? `${number(bound.U2)} ${copy.jph}` : copy.infeasible}</dd>
        </div>)}
      </dl>
      {!data.feasible && <p className="font-semibold text-amber-900">{copy.infeasible}</p>}
      {data.unreachable_od_pairs.length > 0 && <p className="max-h-20 overflow-auto text-amber-900">{copy.od} · {data.unreachable_od_pairs.map(([a, b]) => `${a} → ${b}`).join(', ')}</p>}
      <p className="font-mono text-slate-700">Q<sub>max</sub> ≤ μH / q {daily.jobs_per_wagon ? `· ${number(daily.mu_jobs_per_hour)} × ${daily.shift_hours} / ${daily.jobs_per_wagon}` : ''}</p>
      {daily.q_max == null && <p className="text-slate-600">{copy.missingQ}</p>}
      {contract.Fleet.exceeds_authored_parking && <p className="text-amber-900">{copy.parkingLimit}</p>}
      <details className="rounded-md border border-slate-200 p-2 text-slate-700">
        <summary className="cursor-pointer font-semibold">{copy.contract}</summary>
        <p className="mt-1">{copy.contractNote}</p>
        <p className="mt-1 break-words font-mono">{mapId} · {contract.Traffic_Rules.authority_level} · {contract.Demand.profile} · {contract.Fleet.size} AGVs · {contract.Policy.family}</p>
        <ul className="mt-1 list-disc pl-4">{data.assumptions.map((note) => <li key={note}>{note}</li>)}</ul>
      </details>
    </div>}
  </section>;
}

const planners = {
  T0_contiguous: { color: '#1d4ed8', width: 9, dash: undefined },
  T3_ea_cpsipp: { color: '#7c3aed', width: 6, dash: '11 4' },
  T6_sgm_memir: { color: '#0891b2', width: 3, dash: '3 5' },
};
const canvasWidth = 900;
const canvasHeight = 425;

function RouteCanvas({ copy, geometry, start, goal, onPick, routes }: {
  copy: Copy; geometry: MapGeometry; start: string; goal: string; onPick: (id: string) => void; routes: ABResult | null;
}) {
  const { positions, project } = useMemo(() => {
    let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
    for (const [x, y] of [
      ...geometry.nodes.map(({ x, y }) => [x, y]), ...geometry.edges.flatMap((edge) => edge.centerline ?? []),
    ]) {
      x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
    }
    const scale = Math.min((canvasWidth - 110) / Math.max(x1 - x0, 1), (canvasHeight - 110) / Math.max(y1 - y0, 1));
    const project = ([x, y]: XY): XY => [canvasWidth / 2 + (x - (x0 / 2 + x1 / 2)) * scale, canvasHeight / 2 - (y - (y0 / 2 + y1 / 2)) * scale];
    return { project, positions: new Map(geometry.nodes.map((node) => [node.id, project([node.x, node.y])])) };
  }, [geometry]);
  const radius = geometry.nodes.length > 170 ? 3 : geometry.nodes.length > 25 ? 5 : 8;
  return <svg id="ab-canvas" viewBox={`0 0 ${canvasWidth} ${canvasHeight}`} aria-label={copy.abTitle}
    className="block w-full rounded-lg border border-slate-200 bg-[#f8fafc]">
    <defs><pattern id="ab-grid" width="24" height="24" patternUnits="userSpaceOnUse"><path d="M24 0H0V24" fill="none" stroke="#e4eaf2" /></pattern></defs>
    <rect width={canvasWidth} height={canvasHeight} fill="url(#ab-grid)" />
    {geometry.edges.map((edge) => {
      const a = positions.get(edge.source), b = positions.get(edge.target);
      if (!a || !b) return null;
      return <polyline key={edge.id} points={(edge.centerline?.length ? edge.centerline.map(project) : [a, b]).join(' ')}
        fill="none" stroke="#bcc9da" strokeWidth={geometry.nodes.length > 100 ? 1.25 : 2.5} />;
    })}
    {routes?.results.filter((route) => route.feasible).map((route) => {
      const style = planners[route.planner];
      return <polyline key={route.planner} data-planner={route.planner} points={route.polyline_xy.map(project).join(' ')}
        className="pointer-events-none" fill="none" stroke={style.color} strokeWidth={style.width} strokeDasharray={style.dash} strokeLinejoin="round" strokeLinecap="round" />;
    })}
    {geometry.nodes.map(({ id }) => {
      const [x, y] = positions.get(id)!;
      const selected = id === start || id === goal;
      return <g key={id} role="button" aria-label={id} data-node={id} tabIndex={0} className="cursor-pointer outline-none [&:focus-visible>circle]:stroke-sky-700"
        onClick={() => onPick(id)} onKeyDown={(event) => {
          if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); onPick(id); }
        }}>
        <title>{id}</title>
        <circle cx={x} cy={y} r={radius + 5} fill="transparent" />
        <circle cx={x} cy={y} r={selected ? 13 : radius} fill={id === start ? '#047857' : id === goal ? '#c2410c' : 'white'} stroke={selected ? 'white' : '#6d829f'} strokeWidth={selected ? 2.5 : 1.4} />
        {selected && <text pointerEvents="none" x={x} y={y + 4} textAnchor="middle" fill="white" fontSize={12} fontWeight={800}>{id === start ? 'A' : 'B'}</text>}
        {geometry.nodes.length <= 24 && <text pointerEvents="none" x={x} y={y + (selected ? 28 : radius + 16)} textAnchor="middle" fill="#334155" fontSize={12}>{id}</text>}
      </g>;
    })}
  </svg>;
}

type RouteDemo = { mapId: string; start: string; goal: string };

function RouteWorkbench({ copy, mapId, demo }: MapOptions & { demo?: RouteDemo }) {
  const [geometry, setGeometry] = useState<MapGeometry | null>(null);
  const [start, setStart] = useState('');
  const [goal, setGoal] = useState('');
  const [pick, setPick] = useState<'A' | 'B'>('A');
  const [result, setResult] = useState<ABResult | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let current = true;
    apiRequest<MapGeometry>(`/api/maps/${encodeURIComponent(mapId)}/geometry`).then((graph) => {
      if (!current) return;
      setGeometry(graph);
      setStart(demo?.start ?? graph.edges[0]?.source ?? '');
      setGoal(demo?.goal ?? graph.edges[0]?.target ?? '');
    }).catch((err) => { if (current) setError(errorText(err)); });
    return () => { current = false; };
  }, [mapId, demo]);
  useEffect(() => {
    if (!demo) return;
    let current = true;
    setBusy(true);
    setError('');
    apiRequest<ABResult>(`/api/maps/${encodeURIComponent(mapId)}/route_ab`, null, { start_node: demo.start, goal_node: demo.goal })
      .then((response) => { if (current) setResult(response); })
      .catch((err) => { if (current) setError(errorText(err)); })
      .finally(() => { if (current) setBusy(false); });
    return () => { current = false; };
  }, [mapId, demo]);
  const compare = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setBusy(true);
    setError('');
    setResult(null);
    try {
      setResult(await apiRequest<ABResult>(`/api/maps/${encodeURIComponent(mapId)}/route_ab`, null, { start_node: start, goal_node: goal }));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  const rows = result?.results ?? [];
  return <section className={card} aria-labelledby="ab-title">
    <h2 id="ab-title" className="flex items-center gap-2 text-sm font-bold"><Route className="size-4 text-sky-700" />{copy.abTitle}</h2>
    <p className={`mt-1 ${muted}`}>{copy.abHint}</p>
    <form onSubmit={compare} className="mb-2 mt-3 grid gap-2 sm:grid-cols-[1fr_1fr_auto]">
      <div className={field}><label htmlFor="ab-start" className="font-bold text-emerald-800">{copy.start}</label>
        <select id="ab-start" className={input} value={start} disabled={!geometry || busy} onChange={(event) => { setStart(event.target.value); setResult(null); setPick('B'); }}>
          {geometry?.nodes.map(({ id }) => <option key={id}>{id}</option>)}
        </select>
      </div>
      <div className={field}><label htmlFor="ab-goal" className="font-bold text-orange-800">{copy.goal}</label>
        <select id="ab-goal" className={input} value={goal} disabled={!geometry || busy} onChange={(event) => { setGoal(event.target.value); setResult(null); setPick('A'); }}>
          {geometry?.nodes.map(({ id }) => <option key={id}>{id}</option>)}
        </select>
      </div>
      <button type="submit" className={`${primary} self-end`} disabled={busy || !start || !goal || start === goal}>{busy ? copy.loading : copy.compare}</button>
    </form>
    <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[11px]">
      <button type="button" className={`${secondary} font-mono`} onClick={() => setPick(pick === 'A' ? 'B' : 'A')}>
        {pick === 'A' ? copy.pickA : copy.pickB}
      </button>
      <div className="flex items-center gap-3 font-mono font-semibold text-slate-700">
        {Object.entries(planners).map(([name, style]) => <span key={name} className="inline-flex items-center gap-1">
          <i className="inline-block h-0.5 w-4 rounded" style={{ background: style.color }} />{name.slice(0, 2)}
        </span>)}
      </div>
    </div>
    {geometry ? <RouteCanvas copy={copy} geometry={geometry} start={start} goal={goal} routes={result} onPick={(id) => {
      if (busy) return;
      setResult(null);
      if (pick === 'A') setStart(id); else setGoal(id);
      setPick(pick === 'A' ? 'B' : 'A');
    }} /> : !error && <p role="status" className="rounded-lg border border-slate-200 bg-slate-50 p-8 text-center text-sm text-slate-600">{copy.loadingGeometry}</p>}
    {error && <p role="alert" className="mt-2 text-xs text-rose-800">{error}</p>}
    {result && <div className="mt-3 overflow-x-auto">
      {!result.reachable && <p className="mb-2 text-xs font-semibold text-amber-900">{copy.noRoute}</p>}
      <table id="ab-metrics" className="w-full text-left text-xs">
        <thead className="bg-slate-100 text-slate-700"><tr><th className="p-2" scope="col">{copy.routes}</th>
          {rows.map((route) => <th scope="col" className="p-2 font-mono" key={route.planner} style={{ color: planners[route.planner].color }}>{route.planner}</th>)}
        </tr></thead>
        <tbody className="divide-y divide-slate-100">
          {([
            ['distance_m', copy.distance], ['travel_time_s', copy.travel], ['wait_time_s', copy.wait],
            ['lock_crossings', copy.locks], ['detour_ratio', copy.detour],
          ] as const).map(([metric, label]) => <tr key={metric}>
            <th scope="row" className="p-2 font-medium text-slate-700">{label}</th>
            {rows.map((row) => <td key={row.planner} className="p-2 font-mono tabular-nums">{number(row[metric], metric === 'detour_ratio' ? 2 : metric === 'lock_crossings' ? 0 : 1)}</td>)}
          </tr>)}
          <tr><th scope="row" className="p-2 font-medium text-slate-700">A → B</th>
            {rows.map((row) => <td key={row.planner} title={row.reason ?? undefined} className="max-w-52 break-words p-2 font-mono text-[11px] text-slate-600">
              {row.feasible ? row.route_nodes.join(' → ') : `${copy.notFeasible}${row.reason ? ` · ${row.reason}` : ''}`}
            </td>)}
          </tr>
        </tbody>
      </table>
    </div>}
    <div className="mt-3 flex flex-wrap items-center gap-x-2 gap-y-1 rounded-lg border border-amber-200 bg-amber-50 p-2.5 text-[11px] text-amber-950">
      <ShieldCheck className="size-4 shrink-0" /><strong>{copy.simOnly}</strong>
      <code className="break-all">{result?.hil_boundary ?? HIL_BOUNDARY}</code><code>actuation_enabled=false</code>
    </div>
  </section>;
}

export function MapOnboardingPanel({ t, lang, scenarios, mapId, fleetSize, authority, onSelect, onRegistryChange, demo }: {
  t: Dictionary; lang: Lang; scenarios: ScenarioEntry[]; mapId: string; fleetSize: number; authority: FixedAuthority;
  onSelect: (id: string) => void; onRegistryChange: () => Promise<void>; demo?: RouteDemo;
}) {
  const copy = t.maps;
  const map = scenarios.find((item) => item.scenario_id === mapId);
  return <div id="map-onboarding" className="mx-auto grid w-full max-w-[1700px] gap-4 p-4 lg:p-5">
    <header className="flex flex-wrap items-end justify-between gap-3 rounded-xl border border-sky-200 bg-sky-50/75 px-4 py-3">
      <div>
        <p className="flex items-center gap-1.5 text-[10px] font-bold tracking-[0.12em] text-sky-800"><MapPinned className="size-3.5" />{copy.trackA}</p>
        <h1 className="mt-0.5 text-xl font-bold tracking-tight">{copy.headline}</h1>
        <p className={`mt-0.5 ${muted}`}>{copy.intro}</p>
      </div>
      <label className={field}>{copy.selected}
        <select className={`${input} max-w-full bg-white sm:w-[330px]`} value={mapId} onChange={(event) => onSelect(event.target.value)}>
          {(Object.entries(copy.scenarioTiers) as [ScenarioTier, string][]).map(([tier, label]) => {
            const group = scenarios.filter((entry) => entry.tier === tier);
            return group.length ? <optgroup key={tier} label={label}>{group.map((entry) => <option key={entry.scenario_id} value={entry.scenario_id}>
              {scenarioDisplayName(entry.scenario_id, lang)} · {entry.maturity ?? '—'}{['railway01', 'railway02'].includes(entry.scenario_id) ? (lang === 'zh' ? ' · 仅诊断/差距审计' : ' · Diagnostic/Gap-Audit only') : ''}
            </option>)}</optgroup> : null;
          })}
        </select>
      </label>
    </header>
    {map && <div className="grid items-start gap-4 xl:grid-cols-[minmax(360px,0.85fr)_minmax(0,1.65fr)]">
      <div className="grid gap-4">
        <MapImport copy={copy} mapId={mapId} maps={scenarios.filter((entry) => entry.tier === 'custom_maps')} onSelect={onSelect} onRegistryChange={onRegistryChange} />
        <CapacityCalculator key={mapId} copy={copy} mapId={mapId} fleetReady={map.supported_modes.includes('fixed_layout_fleet')} fleetSize={fleetSize} authority={authority} />
      </div>
      <RouteWorkbench key={mapId} copy={copy} mapId={mapId} demo={demo?.mapId === mapId ? demo : undefined} />
    </div>}
  </div>;
}
