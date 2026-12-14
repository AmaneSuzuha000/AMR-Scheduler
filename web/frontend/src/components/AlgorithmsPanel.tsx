import { Cpu, ShieldCheck } from 'lucide-react';
import type { Dictionary } from '../lib/i18n';
import type { ActiveAlgorithmInfo, ProviderMeta } from '../lib/types';

export interface AlgorithmRoleSpec {
  role: string;
  layer: string;
  capability?: string;
  labelKey: 'algL2Headway' | 'algL2Docking' | 'algL3Dispatch' | 'algL4Rolling' | 'algL5Bottleneck';
}

export const ALGORITHM_ROLES: AlgorithmRoleSpec[] = [
  { role: 'L2', layer: 'L2', capability: 'headway', labelKey: 'algL2Headway' },
  { role: 'L2.docking', layer: 'L2', capability: 'docking', labelKey: 'algL2Docking' },
  { role: 'L3', layer: 'L3', labelKey: 'algL3Dispatch' },
  { role: 'L4', layer: 'L4', labelKey: 'algL4Rolling' },
  { role: 'L5', layer: 'L5', labelKey: 'algL5Bottleneck' },
];

interface AlgorithmsPanelProps {
  t: Dictionary;
  providers: ProviderMeta[];
  selection: Record<string, string>;
  onSelect: (role: string, providerId: string) => void;
  disabled: boolean;
  activeAlgorithms: ActiveAlgorithmInfo[];
}

export function AlgorithmsPanel({
  t,
  providers,
  selection,
  onSelect,
  disabled,
  activeAlgorithms,
}: AlgorithmsPanelProps) {
  const reservations = activeAlgorithms.find(
    (p) => p.provider_id === 'rf_mars_guarded_reservations',
  );

  return (
    <section
      id="algorithms"
      aria-labelledby="algorithms-title"
      className="rounded-xl border border-slate-200/90 bg-white p-2.5 flex flex-col gap-2 shadow-[0_1px_2px_rgba(15,23,42,0.03)]"
    >
      <div className="flex items-center justify-between gap-2 pb-1 border-b border-slate-100">
        <div className="flex items-center gap-1.5">
          <Cpu className="w-3.5 h-3.5 text-sky-600" />
          <h2
            id="algorithms-title"
            className="text-[11px] font-bold tracking-wide text-slate-800 uppercase"
          >
            {t.algorithmsTitle}
          </h2>
        </div>
        <small className="text-[9.5px] text-slate-500">{t.algorithmsSub}</small>
      </div>

      <div className="flex flex-col gap-1.5">
        {ALGORITHM_ROLES.map((spec) => {
          const options = providers.filter(
            (p) =>
              p.layer === spec.layer &&
              (!spec.capability || p.capabilities.includes(spec.capability)),
          );
          const optionIds = new Set(options.map((o) => o.provider_id));
          const active = activeAlgorithms.find(
            (p) => p.layer === spec.layer && optionIds.has(p.provider_id),
          );
          const label = t[spec.labelKey];
          const isNative = active?.backend === 'native';
          const selectedMeta = options.find(
            (o) => o.provider_id === (selection[spec.role] ?? options[0]?.provider_id),
          );
          const equivTier = active?.equivalence_tier ?? selectedMeta?.equivalence_tier;
          const theoremOk = active?.theorem_applicable ?? selectedMeta?.theorem_applicable;
          const scopeNote = active?.theorem_scope_note ?? selectedMeta?.theorem_scope_note;

          return (
            <div
              key={spec.role}
              data-role={spec.role}
              className="alg-row rounded-lg border border-slate-200/80 bg-slate-50/70 px-2 py-1.5 flex flex-col gap-1"
            >
              <div className="grid grid-cols-[minmax(0,1fr)_minmax(118px,1.05fr)] items-center gap-1.5">
                <label
                  htmlFor={`alg-select-${spec.role}`}
                  className="flex items-center gap-1 min-w-0"
                >
                  <span className="text-[9.5px] font-mono-num font-bold px-1 py-0.5 rounded bg-sky-100 text-sky-800 border border-sky-200 shrink-0 leading-none">
                    {spec.layer}
                  </span>
                  <small className="text-[10.5px] font-medium text-slate-700 truncate">
                    {label}
                  </small>
                </label>

                {spec.role === 'L4' ? (
                <select
                  id={`alg-select-${spec.role}`}
                  aria-label={label}
                  disabled={disabled}
                  value={selection[spec.role] ?? options[0]?.provider_id ?? ''}
                  onChange={(e) => onSelect(spec.role, e.target.value)}
                  className="scada-input px-1.5 py-0.5 text-[11px] font-mono-num min-w-0"
                >
                  {options.map((o) => (
                    <option key={o.provider_id} value={o.provider_id}>
                      {o.provider_id}
                    </option>
                  ))}
                </select>
                ) : (
                  <span className="rounded-md border border-slate-200 bg-white px-1.5 py-0.5 text-[10px] font-mono-num truncate" role="status">
                    {active?.provider_id ?? selectedMeta?.provider_id ?? '—'}
                  </span>
                )}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-1 pt-0.5 border-t border-slate-200/70">
                <div className="flex items-center gap-1 min-w-0">
                  <strong className="text-[10px] font-mono-num font-bold text-sky-800 truncate">
                    {active?.provider_id ?? 'N/A'}
                  </strong>
                  {equivTier && (
                    <span className="equiv-tier text-[9px] font-mono-num px-1 py-0 rounded border border-sky-200 bg-sky-50 text-sky-800 font-semibold shrink-0">
                      {equivTier}
                    </span>
                  )}
                  {equivTier && (
                    <span
                      title={scopeNote ?? undefined}
                      className={`text-[9px] font-mono-num px-1 py-0 rounded border shrink-0 ${
                        theoremOk
                          ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                          : 'border-slate-200 bg-slate-100 text-slate-600'
                      }`}
                    >
                      {theoremOk ? t.theoremApplicable : t.theoremScopedOut}
                    </span>
                  )}
                </div>
                <small
                  className={`backend text-[9.5px] font-mono-num font-medium px-1.5 py-0 rounded border shrink-0 ${
                    !active
                      ? 'border-slate-200 bg-slate-100 text-slate-500'
                      : isNative
                        ? 'border-emerald-300 bg-emerald-50 text-emerald-800'
                        : 'border-amber-300 bg-amber-50 text-amber-800'
                  }`}
                >
                  {active ? `${active.backend} · ${active.version}` : t.noCommittedProvider}
                </small>
              </div>

              {scopeNote && (
                <small className="theorem-scope text-[9px] text-slate-500 leading-tight line-clamp-2">
                  {scopeNote}
                </small>
              )}
              <small className="fallback text-[9.5px] text-slate-500 leading-tight break-words empty:hidden">
                {active?.fallback_reason ?? (active ? t.fallbackNa : '')}
              </small>
            </div>
          );
        })}
      </div>

      {/* Guarded Reservation Kernel Indicator */}
      <div className="rounded-lg border border-slate-200 bg-slate-50 px-2 py-1 flex items-center gap-1.5">
        <ShieldCheck
          className={`w-3.5 h-3.5 shrink-0 ${
            reservations?.backend === 'native' ? 'text-emerald-600' : 'text-amber-600'
          }`}
        />
        <small
          id="reservation-backend"
          className="text-[10px] font-mono-num text-slate-700 font-medium break-words"
        >
          {reservations
            ? `${t.reservationsPrefix} · ${reservations.backend}${
                reservations.fallback_reason ? ` · ${reservations.fallback_reason}` : ''
              }`
            : `${t.reservationsPrefix} · N/A`}
        </small>
      </div>
    </section>
  );
}
