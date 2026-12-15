import {
  FileCheck2,
  Languages,
  PanelBottom,
  PanelLeft,
  PanelRight,
  Radio,
  RefreshCw,
  ShieldAlert,
  Wifi,
  WifiOff,
} from 'lucide-react';
import type { AuthorityLevel, ConnectionState, FramePayload, Lang, MapData, MapMaturity } from '../lib/types';
import type { Dictionary } from '../lib/i18n';

interface TopBarProps {
  t: Dictionary;
  lang: Lang;
  onToggleLang: () => void;
  frame: FramePayload | null;
  map?: MapData | null;
  authority: AuthorityLevel;
  maturity?: MapMaturity | null;
  sessionId: string | null;
  lifecycle: string | null;
  connection: ConnectionState;
  onReconnect: () => void;
  onOpenMapAudit?: () => void;
  leftOpen: boolean;
  rightOpen: boolean;
  bottomOpen: boolean;
  onToggleLeft: () => void;
  onToggleRight: () => void;
  onToggleBottom: () => void;
}

export function TopBar({
  t,
  lang,
  onToggleLang,
  frame,
  authority,
  maturity,
  map,
  sessionId,
  lifecycle,
  connection,
  onReconnect,
  onOpenMapAudit,
  leftOpen,
  rightOpen,
  bottomOpen,
  onToggleLeft,
  onToggleRight,
  onToggleBottom,
}: TopBarProps) {
  const mode = frame?.data_source ?? 'No session';
  const freshness = frame?.input_freshness;
  const observation = freshness?.availability ?? 'unavailable';
  const age = freshness?.age_s;
  // Error states must never keep the green "live" chrome: derive one boolean and
  // apply it consistently to the lifecycle pill, the source badge and the pulse.
  const errored = lifecycle === 'error';
  const running = lifecycle === 'running';

  const freshnessParts: string[] = [];
  if (frame) {
    freshnessParts.push(
      age == null ? observation : `${observation} · ${age.toFixed(1)} s`,
    );
    if (observation === 'observed' && freshness?.fresh === false) {
      freshnessParts.push(t.staleInput);
    }
    if (mode === 'PHYSICAL_F3_DEFERRED') {
      freshnessParts.push(t.actuationDisabled);
    }
  }
  const freshnessText = freshnessParts.join(' · ');

  const cursorText = frame
    ? `${t.framePrefix} ${frame.frame_seq} · ${t.revisionPrefix} ${frame.state_revision}` +
      (mode === 'OFFLINE_REPLAY' && frame.source_provenance?.recorded_frame_seq != null
        ? ` · ${t.replayCursor} ${frame.source_provenance.recorded_frame_seq}`
        : '')
    : '';

  const connLabel = {
    idle: '',
    connecting: t.connecting,
    connected: t.socketConnected,
    stale: t.socketStale,
  }[connection];

  const badgeTone = errored
    ? 'border-rose-300 bg-rose-50 text-rose-800'
    : mode === 'SIMULATION_LIVE'
      ? 'border-emerald-300 bg-emerald-50 text-emerald-800'
      : mode === 'OFFLINE_REPLAY'
        ? 'border-indigo-300 bg-indigo-50 text-indigo-800'
        : mode === 'PHYSICAL_F3_DEFERRED'
          ? 'border-amber-300 bg-amber-50 text-amber-800'
          : 'border-slate-300 bg-slate-100 text-slate-600';

  // Only an actively running simulation pulses; stopped / finished / errored
  // sessions freeze the dot so the header stops implying live progress.
  const dotTone = errored
    ? 'bg-rose-500'
    : mode === 'SIMULATION_LIVE'
      ? `bg-emerald-500${running ? ' status-pulse' : ''}`
      : mode === 'OFFLINE_REPLAY'
        ? 'bg-indigo-500'
        : mode === 'PHYSICAL_F3_DEFERRED'
          ? `bg-amber-500${running ? ' status-pulse' : ''}`
          : 'bg-slate-400';

  const lifecycleDot = errored
    ? 'bg-rose-500'
    : running
      ? 'bg-sky-500 status-pulse'
      : lifecycle === 'paused'
        ? 'bg-amber-500'
        : lifecycle === 'finished'
          ? 'bg-emerald-500'
          : 'bg-slate-400';

  const lifecycleTone = errored
    ? 'border-rose-300 bg-rose-50'
    : 'border-slate-200 bg-slate-50';

  return (
    <header className="h-[54px] w-full max-w-full shrink-0 overflow-x-clip border-b border-slate-200 bg-white px-2 xl:px-3.5 flex items-center justify-between gap-1.5 xl:gap-3 z-20 shadow-[0_1px_2px_rgba(15,23,42,0.04)]">
      {/* Left: Brand identity & live clock (always allowed to shrink/truncate) */}
      <div className="flex flex-1 items-center gap-2 xl:gap-3 min-w-0">
        <div className="flex items-center gap-2 xl:gap-2.5 min-w-0">
          <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-sky-600 to-cyan-600 flex items-center justify-center shrink-0 shadow-sm">
            <svg viewBox="0 0 24 24" className="w-4.5 h-4.5 text-white" fill="none" stroke="currentColor" strokeWidth="2.1">
              <path d="M4 18h16M6 14l6-9 6 9H6z" strokeLinecap="round" strokeLinejoin="round" />
              <circle cx="12" cy="12" r="1.6" fill="currentColor" stroke="none" />
            </svg>
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2 min-w-0">
              <h1 className="text-[14px] font-bold tracking-tight text-slate-900 truncate">
                {t.appTitle}
              </h1>
              <span className="hidden sm:inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-mono-num font-semibold bg-sky-50 text-sky-700 border border-sky-200 shrink-0">
                v4.1.0
              </span>
            </div>
            <p className="text-[11px] text-slate-500 truncate hidden 2xl:block">
              {t.appSubtitle}
            </p>
          </div>
        </div>

        <div className="h-5 w-px bg-slate-200 hidden md:block shrink-0" />

        {/* Live Session Clock & Lifecycle Pill */}
        <div
          className={`hidden md:flex items-center gap-2 px-2 xl:px-2.5 py-1 rounded-md border min-w-0 ${lifecycleTone}`}
        >
          <span className={`w-2 h-2 rounded-full shrink-0 ${lifecycleDot}`} />
          <output id="lifecycle" className="text-[11.5px] font-mono-num text-slate-700 font-medium max-w-[130px] xl:max-w-[170px] truncate">
            {sessionId ? `${lifecycle} · ${sessionId}` : t.ready}
          </output>
          {frame && (
            <>
              <span className="text-slate-300">|</span>
              <span className="hidden xl:inline text-[11.5px] font-mono-num font-semibold text-sky-700 shrink-0">
                T={frame.sim_time_s.toFixed(1)}s
              </span>
            </>
          )}
        </div>
      </div>

      {/* Right: Provenance Strip + Workspace Toggles + Language */}
      <section
        id="provenance"
        aria-label="Session provenance"
        className="flex items-center gap-1 xl:gap-1.5 min-w-0 shrink-0"
      >
        {/* Provenance Strip + Workspace Toggles + Language */}
        <div className="hidden sm:flex shrink-0 items-center gap-1 text-[10.5px] font-semibold">
          <span id="authority-badge" data-authority={authority} title={t.maps.authority}
            className={`rounded-md border px-2 py-1 ${authority === 'A2_LAYOUT_CODESIGN' ? 'border-violet-200 bg-violet-50 text-violet-800'
              : authority === 'A1_FIXED_TRAFFIC_ORG' ? 'border-teal-200 bg-teal-50 text-teal-800' : 'border-sky-200 bg-sky-50 text-sky-800'}`}>
            <span className="hidden xl:inline">{t.maps.authorityNames[authority]}</span>
            <span className="xl:hidden">{authority.slice(0, 2)}</span>
          </span>
          <span id="maturity-badge" title={t.maps.maturity} className="rounded-md border border-slate-200 bg-slate-50 px-2 py-1 font-mono text-slate-700">
            {maturity ?? '—'}
          </span>
        </div>
        {map?.asset_origin && (
          <span
            id="asset-badge"
            title={map.asset_sha256 ?? map.asset_origin}
            className="hidden 2xl:inline-flex items-center gap-1 px-2 py-1 rounded-md border border-slate-200 bg-slate-50 text-[10.5px] font-mono-num text-slate-700 shrink-0"
          >
            {map.asset_origin}
            {map.asset_sha256 ? ` · ${map.asset_sha256.slice(0, 8)}` : ''}
          </span>
        )}
        {onOpenMapAudit && (
          <button
            id="open-map-audit"
            type="button"
            onClick={onOpenMapAudit}
            className="hidden sm:inline-flex items-center gap-1 px-2 py-1 rounded-md text-[11px] font-semibold bg-white border border-slate-300 text-slate-700 hover:border-sky-500 hover:text-sky-700 cursor-pointer transition shrink-0"
          >
            <FileCheck2 className="w-3.5 h-3.5 text-sky-600" />
            <span className="hidden xl:inline">{t.mapAuditBtn}</span>
          </button>
        )}
        <div className="flex items-center gap-1 xl:gap-2 shrink-0">
          {/* data-mode keeps the canonical provenance contract; the error tone and
              the separate ERROR chip carry the failure state without touching it. */}
          <span
            id="source-badge"
            data-mode={mode}
            role="status"
            aria-label={mode}
            title={errored ? `ERROR · ${mode}` : mode}
            className={`inline-flex items-center gap-1.5 px-1.5 xl:px-2.5 py-1 rounded-md border text-[11.5px] font-mono-num font-semibold tracking-tight shrink-0 ${badgeTone}`}
          >
            <span className={`w-1.5 h-1.5 rounded-full ${dotTone}`} />
            {mode}
          </span>
          {errored && (
            <span
              id="source-error"
              title={`ERROR · ${mode}`}
              className="inline-flex items-center px-1.5 py-1 rounded-md border border-rose-300 bg-rose-50 text-[10px] font-bold tracking-wide text-rose-700 shrink-0"
            >
              ERROR
            </span>
          )}
        </div>

        {/* Cursor & Freshness telemetry */}
        <div className="hidden lg:flex flex-col items-end leading-tight shrink-0">
          <div className="flex items-center gap-1.5 text-[11px] font-mono-num text-slate-700 min-w-0 max-w-full">
            <small id="cursor" className="hidden 2xl:inline text-[11px] text-slate-800 font-medium truncate max-w-[155px]">
              {cursorText}
            </small>
            <small
              id="connection"
              data-connection={connection}
              role="status"
              className={`inline-flex items-center gap-1 text-[11px] font-medium shrink-0 ${
                connection === 'idle'
                  ? 'text-slate-500'
                  : connection === 'stale'
                    ? 'px-1.5 py-0.5 rounded border border-amber-300 bg-amber-50 text-amber-700'
                    : connection === 'connected'
                      ? 'px-1.5 py-0.5 rounded border border-emerald-300 bg-emerald-50 text-emerald-700'
                      : 'px-1.5 py-0.5 rounded border border-slate-200 bg-slate-100 text-slate-600'
              }`}
            >
              {connection === 'connected' && <Wifi className="w-3 h-3" />}
              {connection === 'stale' && <WifiOff className="w-3 h-3" />}
              {connection === 'connecting' && <Radio className="w-3 h-3 animate-pulse" />}
              {connLabel}
            </small>
          </div>
          <small
            id="freshness"
            className={`hidden 2xl:block text-[10.5px] font-mono-num truncate ${
              mode === 'PHYSICAL_F3_DEFERRED' || freshness?.fresh === false
                ? 'text-amber-700 font-medium'
                : 'text-slate-500'
            }`}
          >
            {mode === 'PHYSICAL_F3_DEFERRED' && (
              <ShieldAlert className="inline w-3 h-3 mr-1 -mt-0.5 text-amber-600" />
            )}
            {freshnessText}
          </small>
        </div>

        {/* Reconnect button */}
        <button
          id="reconnect"
          type="button"
          hidden={!frame}
          disabled={connection === 'connecting'}
          onClick={onReconnect}
          title={t.reconnect}
          className="inline-flex items-center gap-1 px-1.5 xl:px-2 py-1 rounded-md text-[11.5px] font-medium bg-white border border-slate-300 text-slate-700 hover:border-sky-500 hover:text-sky-700 disabled:opacity-45 cursor-pointer transition shrink-0"
        >
          <RefreshCw className={`w-3 h-3 ${connection === 'connecting' ? 'animate-spin' : ''}`} />
          <span className="hidden lg:inline">{t.reconnect}</span>
        </button>

        <div className="h-5 w-px bg-slate-200 shrink-0" />

        {/* Panel Layout Toggles */}
        <div className="flex items-center gap-0.5 bg-slate-100 border border-slate-200 rounded-md p-0.5 shrink-0">
          <button
            type="button"
            title={t.toggleLeft}
            aria-label={t.toggleLeft}
            aria-pressed={leftOpen}
            onClick={onToggleLeft}
            className={`p-1.5 rounded transition cursor-pointer ${
              leftOpen
                ? 'bg-white text-sky-700 shadow-xs'
                : 'text-slate-500 hover:text-slate-800'
            }`}
          >
            <PanelLeft className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            title={t.toggleBottom}
            aria-label={t.toggleBottom}
            aria-pressed={bottomOpen}
            onClick={onToggleBottom}
            className={`p-1.5 rounded transition cursor-pointer ${
              bottomOpen
                ? 'bg-white text-sky-700 shadow-xs'
                : 'text-slate-500 hover:text-slate-800'
            }`}
          >
            <PanelBottom className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            title={t.toggleRight}
            aria-label={t.toggleRight}
            aria-pressed={rightOpen}
            onClick={onToggleRight}
            className={`p-1.5 rounded transition cursor-pointer ${
              rightOpen
                ? 'bg-white text-sky-700 shadow-xs'
                : 'text-slate-500 hover:text-slate-800'
            }`}
          >
            <PanelRight className="w-3.5 h-3.5" />
          </button>
        </div>

        {/* Language Toggle Pill */}
        <button
          id="lang-toggle"
          type="button"
          onClick={onToggleLang}
          aria-label={lang === 'zh' ? 'Switch to English' : '切换为中文'}
          className="inline-flex items-center gap-1 xl:gap-1.5 px-2 xl:px-2.5 py-1 rounded-md text-[11.5px] font-semibold bg-white border border-slate-300 text-slate-700 hover:border-sky-500 hover:text-sky-700 cursor-pointer transition shrink-0"
        >
          <Languages className="w-3.5 h-3.5 text-sky-600" />
          <span className="font-mono-num">{lang === 'zh' ? '中 / EN' : 'EN / 中'}</span>
        </button>
      </section>
    </header>
  );
}
