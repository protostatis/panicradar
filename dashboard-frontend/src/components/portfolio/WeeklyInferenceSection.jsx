import { useEffect, useId, useState } from 'react';
import { Kicker, Panel, ToneBadge } from '../ui';
import {
  DIAGNOSTIC_ASSETS,
  formatDiagnosticWeight,
} from '../../utils/recordedDiagnostics';
import { parseWeeklyDiagnostics } from '../../utils/weeklyDiagnostics';
import RecordedDiagnosticsPanel from './RecordedDiagnosticsPanel';

const ASSET_COLORS = {
  BTC: '#fb923c',
  ETH: '#818cf8',
  USD: '#64748b',
};

export default function WeeklyInferenceSection({ onDecisionDate }) {
  const [state, setState] = useState({ loading: true, data: null });
  const [showDiagnostics, setShowDiagnostics] = useState(false);
  const detailsPanelId = useId();

  useEffect(() => {
    let active = true;
    fetch('/api/portfolio/weekly-diagnostics')
      .then((response) => {
        if (!response.ok) throw new Error(`Request failed: ${response.status}`);
        return response.json();
      })
      .then((body) => {
        if (!active) return;
        const parsed = parseWeeklyDiagnostics(body);
        setState({ loading: false, data: parsed });
        if (parsed?.diagnostics?.identity?.decision_date) {
          onDecisionDate?.(parsed.diagnostics.identity.decision_date);
        }
      })
      .catch(() => {
        if (active) setState({ loading: false, data: null });
      });
    return () => {
      active = false;
    };
  }, [onDecisionDate]);

  const data = state.data;
  const diagnostics = data?.diagnostics || null;
  const allocation =
    diagnostics?.allocation?.status === 'recorded' || diagnostics?.allocation?.status === 'partial'
      ? diagnostics.allocation.assets
      : null;

  const badgeProps = state.loading
    ? { toneKey: 'neutral', label: 'Loading' }
    : !data || data.status === 'unavailable'
      ? { toneKey: 'neutral', label: 'Unavailable' }
      : data.status === 'stale'
        ? { toneKey: 'warn', label: 'Stale snapshot' }
        : { toneKey: 'calm', label: 'Live scheduled paper' };

  return (
    <section aria-labelledby="weekly-inference-heading" className="space-y-4">
      <Panel pad="lg" className="border-cyan-400/20">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <Kicker tick>Latest scheduled weekly inference</Kicker>
            <h2
              id="weekly-inference-heading"
              className="font-display mt-2 flex flex-wrap items-baseline gap-x-3 text-xl font-semibold tracking-tight text-slate-50"
            >
              <span>Macro Allocator · Weekly Paper Target</span>
              {diagnostics?.identity?.decision_date && (
                <span className="radar-tabular whitespace-nowrap text-sm font-medium text-cyan-300">
                  {diagnostics.identity.decision_date}
                </span>
              )}
            </h2>
            <p className="mt-1 text-sm text-slate-400">
              Updated Fridays at 00:15 UTC from the private M2 store, separate from the frozen
              2016–2026 historical replay. Each Friday cutoff is published ahead of the following
              Friday&rsquo;s 7-day return window.
            </p>
          </div>
          <ToneBadge toneKey={badgeProps.toneKey} label={badgeProps.label} />
        </div>

        {state.loading ? (
          <p role="status" className="mt-5 text-sm text-slate-400">
            Loading latest weekly inference snapshot…
          </p>
        ) : !data || data.status === 'unavailable' || !diagnostics ? (
          <p role="status" className="mt-5 text-sm text-slate-400">
            No valid weekly inference snapshot is available yet. Historical replay figures are
            never substituted.
          </p>
        ) : (
          <div className="mt-5 space-y-5">
            {data.status === 'stale' && (
              <p
                role="status"
                className="rounded-lg border border-amber-400/25 bg-amber-400/[0.06] p-3 text-sm text-amber-200"
              >
                The latest weekly snapshot is stale ({data.stale_reason}); its original decision
                date (<span className="radar-tabular whitespace-nowrap">{diagnostics.identity.decision_date}</span>)
                and recorded values remain visible.
              </p>
            )}

            {allocation && (
              <div className="grid gap-4 lg:grid-cols-[1.35fr_1fr]">
                <div className="space-y-4">
                  <div
                    className="flex h-2.5 w-full overflow-hidden rounded-full bg-slate-800"
                    role="img"
                    aria-label={DIAGNOSTIC_ASSETS.map(
                      (asset) => `${asset} ${formatDiagnosticWeight(allocation[asset])}`,
                    ).join(', ')}
                  >
                    {DIAGNOSTIC_ASSETS.map((asset) => (
                      <div
                        key={asset}
                        style={{
                          width: `${allocation[asset] * 100}%`,
                          backgroundColor: ASSET_COLORS[asset],
                        }}
                      />
                    ))}
                  </div>
                  <div className="grid grid-cols-3 gap-3">
                    {DIAGNOSTIC_ASSETS.map((asset) => (
                      <div
                        key={asset}
                        className="rounded-lg border border-slate-800/90 bg-slate-950/50 p-3"
                      >
                        <div className="flex items-center gap-2 text-xs font-medium text-slate-400">
                          <span
                            className="h-2 w-2 rounded-full"
                            style={{ backgroundColor: ASSET_COLORS[asset] }}
                            aria-hidden="true"
                          />
                          {asset}
                        </div>
                        <p className="radar-tabular mt-1.5 text-lg font-semibold text-slate-50 sm:text-xl">
                          {formatDiagnosticWeight(allocation[asset])}
                        </p>
                      </div>
                    ))}
                  </div>
                </div>

                <dl className="space-y-2.5 rounded-lg border border-slate-800/90 bg-slate-950/40 p-4 text-xs">
                  <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
                    <dt className="whitespace-nowrap text-slate-500">Decision date</dt>
                    <dd className="radar-tabular whitespace-nowrap text-right font-medium text-slate-200">
                      {diagnostics.identity.decision_date}
                    </dd>
                  </div>
                  <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
                    <dt className="whitespace-nowrap text-slate-500">UTC cutoff</dt>
                    <dd className="radar-tabular whitespace-nowrap text-right text-slate-300">
                      {diagnostics.identity.cutoff}
                    </dd>
                  </div>
                  <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
                    <dt className="whitespace-nowrap text-slate-500">Model version</dt>
                    <dd className="whitespace-nowrap text-right font-mono text-slate-300">
                      {data.model_version}
                    </dd>
                  </div>
                  <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
                    <dt className="whitespace-nowrap text-slate-500">Input audit</dt>
                    <dd className="text-right text-slate-300">
                      {diagnostics.inputs.status === 'unavailable'
                        ? diagnostics.inputs.reason
                        : diagnostics.inputs.input_audit_status}
                    </dd>
                  </div>
                  <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
                    <dt className="whitespace-nowrap text-slate-500">Run ID</dt>
                    <dd
                      className="whitespace-nowrap text-right font-mono text-cyan-300"
                      title={data.run_id}
                    >
                      {data.run_id.slice(0, 12)}…
                    </dd>
                  </div>
                </dl>
              </div>
            )}

            <div className="rounded-lg border border-slate-800/80 bg-slate-950/30">
              <button
                type="button"
                aria-expanded={showDiagnostics}
                aria-controls={detailsPanelId}
                onClick={() => setShowDiagnostics((open) => !open)}
                className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left text-xs font-medium text-slate-300 transition-colors hover:text-cyan-200"
              >
                <span>Inspect full weekly inference diagnostics &amp; audit trail</span>
                <span aria-hidden="true" className="text-slate-500">
                  {showDiagnostics ? '▴' : '▾'}
                </span>
              </button>
              {showDiagnostics && (
                <div id={detailsPanelId} className="border-t border-slate-800/80 p-4">
                  <RecordedDiagnosticsPanel
                    diagnostics={diagnostics}
                    evidenceLabel="Weekly inference evidence"
                  />
                </div>
              )}
            </div>
          </div>
        )}
      </Panel>
    </section>
  );
}
