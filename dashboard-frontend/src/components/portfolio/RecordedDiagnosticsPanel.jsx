import { useId } from 'react';
import { DIAGNOSTIC_ASSETS, formatDiagnosticDelta, formatDiagnosticWeight } from '../../utils/recordedDiagnostics';

const isRecorded = (section) => section?.status === 'recorded' || section?.status === 'partial';

const StatusNote = ({ section }) => (
  <span className="text-xs text-slate-500">
    {section?.status === 'unavailable' ? section.reason : section?.status === 'partial' ? 'Partial evidence recorded' : 'Recorded'}
  </span>
);

/**
 * Render a diagnostics artifact produced by build_recorded_diagnostics.py for
 * one model and decision date. Callers must supply a parsed artifact and keep
 * unavailable fields unavailable; this panel never infers missing attribution.
 */
export default function RecordedDiagnosticsPanel({
  diagnostics,
  evidenceLabel = 'Historical replay evidence',
  onAuditToggle,
}) {
  const headingId = useId();

  if (!diagnostics) {
    return (
      <section className="radar-card p-5 text-sm text-slate-400" aria-label="Recorded model diagnostics">
        Recorded diagnostics are unavailable for this decision date. The allocation above is unchanged.
      </section>
    );
  }
  const allocation = diagnostics.allocation;
  const delta = diagnostics.delta_from_prior_frame;
  const seeds = diagnostics.seed_disagreement;
  const hasRecordedSeeds = isRecorded(seeds);

  return (
    <section className="radar-panel space-y-4 p-5 sm:p-6" aria-labelledby={headingId}>
      <div>
        <span className="radar-kicker radar-kicker--tick">Recorded diagnostics</span>
        <h3 id={headingId} className="font-display mt-2 flex flex-wrap items-baseline gap-x-2 text-lg font-semibold text-slate-100">
          <span>Evidence recorded for {diagnostics.identity.label}</span>
          <span className="radar-tabular whitespace-nowrap text-sm font-normal text-slate-400">
            {diagnostics.identity.decision_date}
          </span>
        </h3>
        <p className="mt-1 text-xs leading-relaxed text-slate-400">
          {evidenceLabel}, not a causal attribution, confidence estimate, or live signal.
          {' '}Cutoff: <span className="radar-tabular whitespace-nowrap">{diagnostics.identity.cutoff}</span>.
        </p>
        <p className="mt-1 text-xs text-amber-200">{diagnostics.decision_status}</p>
      </div>

      <div className={hasRecordedSeeds ? 'grid gap-4 md:grid-cols-2' : 'grid gap-4'}>
        <div className="radar-card p-4">
          <div className="flex items-center justify-between gap-2">
            <h4 className="text-xs font-semibold uppercase tracking-[0.14em] text-slate-400">Target weights</h4>
            <StatusNote section={allocation} />
          </div>
          {isRecorded(allocation) ? (
            <dl className="mt-3 space-y-2 text-sm">
              {DIAGNOSTIC_ASSETS.map((asset) => (
                <div key={asset} className="flex justify-between gap-3">
                  <dt className="text-slate-400">{asset}</dt>
                  <dd className="radar-tabular text-slate-100">
                    {formatDiagnosticWeight(allocation.assets[asset])}
                    {isRecorded(delta) && (
                      <span className="ml-2 text-xs text-slate-400">
                        {formatDiagnosticDelta(delta.assets[asset])} vs prior frame
                      </span>
                    )}
                  </dd>
                </div>
              ))}
            </dl>
          ) : (
            <p className="mt-2 text-sm text-slate-400">{allocation?.reason || 'Allocation not recorded.'}</p>
          )}
          {delta?.definition && <p className="mt-3 text-[0.68rem] leading-relaxed text-slate-500">{delta.definition}</p>}
        </div>

        {hasRecordedSeeds && (
          <div className="radar-card p-4">
            <div className="flex items-center justify-between gap-2">
              <h4 className="text-xs font-semibold uppercase tracking-[0.14em] text-slate-400">Seed disagreement</h4>
              <StatusNote section={seeds} />
            </div>
            <p className="mt-2 text-xs text-slate-400">
              {seeds.seed_count} recorded seed paths · range of target weights (not uncertainty).
            </p>
            {seeds.missing_seed_ids?.length > 0 && (
              <p className="mt-2 text-xs text-amber-200">Missing seed evidence: {seeds.missing_seed_ids.join(', ')}</p>
            )}
            <details
              className="mt-3 rounded-lg border border-slate-800/80 bg-slate-950/40 px-3 py-2 text-xs"
              onToggle={(event) => onAuditToggle?.(event.currentTarget.open)}
            >
              <summary className="cursor-pointer select-none font-medium text-slate-300 hover:text-cyan-200">
                Show per-asset seed range table &amp; provenance
              </summary>
              <div className="mt-3 overflow-x-auto border-t border-slate-800/70 pt-2.5">
                <table className="w-full min-w-[18rem] text-left text-xs">
                  <thead className="text-slate-500">
                    <tr><th className="py-1 font-medium">Asset</th><th className="py-1 font-medium">Min</th><th className="py-1 font-medium">Max</th><th className="py-1 font-medium">Range</th></tr>
                  </thead>
                  <tbody>
                    {DIAGNOSTIC_ASSETS.map((asset) => (
                      <tr key={asset} className="border-t border-slate-800/70">
                        <td className="py-1.5 text-slate-300">{asset}</td>
                        <td className="radar-tabular py-1.5 text-slate-300">{formatDiagnosticWeight(seeds.per_asset[asset].min)}</td>
                        <td className="radar-tabular py-1.5 text-slate-300">{formatDiagnosticWeight(seeds.per_asset[asset].max)}</td>
                        <td className="radar-tabular py-1.5 text-slate-300">{formatDiagnosticWeight(seeds.per_asset[asset].range)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {seeds.definition && <p className="mt-2 text-[0.68rem] leading-relaxed text-slate-500">{seeds.definition}</p>}
              <p className="mt-2.5 border-t border-slate-800/70 pt-2 text-[0.68rem] leading-relaxed text-slate-500">
                Source: <code className="break-all [overflow-wrap:anywhere]">{diagnostics.provenance.source}</code> · SHA-256 <code className="break-all [overflow-wrap:anywhere]">{diagnostics.provenance.sha256.slice(0, 12)}…</code> · {diagnostics.research_status}.
              </p>
            </details>
          </div>
        )}
      </div>

      <div className="grid gap-3 border-t border-slate-800/80 pt-4 text-xs sm:grid-cols-2">
        <p className="break-words">
          <span className="font-medium text-slate-300">Inputs:</span>{' '}
          {diagnostics.inputs.status === 'unavailable'
            ? diagnostics.inputs.reason
            : (
              <>
                cutoff <span className="radar-tabular whitespace-nowrap">{diagnostics.inputs.cutoff}</span> · audit{' '}
                <span className="whitespace-nowrap">{diagnostics.inputs.input_audit_status}</span> · fingerprint{' '}
                <code className="break-all [overflow-wrap:anywhere]">{diagnostics.inputs.input_fingerprint}</code>
              </>
            )}
        </p>
        <p>
          <span className="font-medium text-slate-300">Costs:</span>{' '}
          {diagnostics.costs.status === 'unavailable'
            ? diagnostics.costs.reason
            : `${diagnostics.costs.cost_bps} bps recorded${diagnostics.costs.cost_rule ? ` — ${diagnostics.costs.cost_rule}` : ''}${diagnostics.costs.units ? ` — ${diagnostics.costs.units}` : ''}${diagnostics.costs.scope ? `; ${diagnostics.costs.scope}` : ''}`}
        </p>
        {!hasRecordedSeeds && (
          <p>
            <span className="font-medium text-slate-300">Seed disagreement:</span>{' '}
            {seeds?.reason || 'Seed evidence not recorded.'}
          </p>
        )}
        <p><span className="font-medium text-slate-300">Feature attribution:</span> {diagnostics.feature_attribution.reason || 'Recorded.'}</p>
        <p><span className="font-medium text-slate-300">Policy sensitivity:</span> {diagnostics.policy_sensitivity.reason || 'Recorded.'}</p>
      </div>
      {!hasRecordedSeeds && (
        <p className="text-[0.68rem] leading-relaxed text-slate-500">
          Source: <code className="break-all [overflow-wrap:anywhere]">{diagnostics.provenance.source}</code> · SHA-256 <code className="break-all [overflow-wrap:anywhere]">{diagnostics.provenance.sha256.slice(0, 12)}…</code> · {diagnostics.research_status}.
        </p>
      )}
    </section>
  );
}
