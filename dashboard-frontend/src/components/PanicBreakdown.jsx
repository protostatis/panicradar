import { Link } from 'react-router-dom';
import { levelToTone, tone } from './ui/tones';
import { formatRatePercent } from '../utils/format';
import {
  explainPanicComponent,
  summarizePanicBreakdown,
} from '../utils/panicBreakdown';

const statusLabel = (component) => {
  if (component.available !== false) return null;
  if (component.key === 'relative_shift') return 'Fallback';
  return 'Unavailable';
};

const componentColor = (component) =>
  component.key === 'market_fear' ? 'bg-amber-400/80' : 'bg-cyan-400/85';

const componentDot = (component) =>
  component.key === 'market_fear' ? 'bg-amber-400' : 'bg-cyan-400';

const sourceDot = (source) =>
  source.key === 'market' ? 'bg-amber-400' : 'bg-cyan-400';

const componentPoints = (component) => {
  const points = component?.points;
  return typeof points === 'number' && Number.isFinite(points) ? points : 0;
};

const signedDecimal = (value, digits = 3) =>
  `${value > 0 ? '+' : ''}${value.toFixed(digits)}`;

const sentimentRows = (sentiment) => [
  { key: 'bearish', label: 'Bearish', toneKey: 'bear', ...sentiment.bearish, barClass: 'bg-red-400' },
  { key: 'neutral', label: 'Neutral', toneKey: 'neutral', ...sentiment.neutral, barClass: 'bg-slate-500' },
  { key: 'bullish', label: 'Bullish', toneKey: 'bull', ...sentiment.bullish, barClass: 'bg-green-400' },
];

/**
 * Render the authoritative component breakdown returned by
 * GET /api/dashboard/panic-score. This component does not re-derive the score.
 */
const PanicBreakdown = ({ panic, loading = false, showLink = true, className = '' }) => {
  if (loading) {
    return (
      <div className={`radar-panel p-5 sm:p-6 lg:p-7 ${className}`.trim()}>
        <h2 className="font-display text-xl font-semibold text-slate-100">What’s inside the Panic Score</h2>
        <p className="mt-2 text-sm text-slate-400">Loading the latest 24-hour breakdown…</p>
      </div>
    );
  }

  if (!panic) {
    return (
      <div className={`radar-panel p-5 sm:p-6 lg:p-7 ${className}`.trim()}>
        <div className="text-xs font-medium text-slate-400">24-hour score</div>
        <h2 className="font-display mt-2 text-xl font-semibold text-slate-100">Live breakdown unavailable</h2>
        <p className="mt-2 max-w-2xl text-sm leading-relaxed text-slate-400">
          The panic-score feed could not be loaded. No missing value has been replaced with zero.
        </p>
        <Link to="/learn/panic-score" className="radar-link mt-2 text-sm font-medium text-cyan-300 hover:text-cyan-200">
          Read the methodology →
        </Link>
      </div>
    );
  }

  if (!panic.components?.length) {
    return (
      <div className={`radar-panel p-5 sm:p-6 lg:p-7 ${className}`.trim()}>
        <div className="text-xs font-medium text-slate-400">24-hour score</div>
        <h2 className="font-display mt-2 text-xl font-semibold text-slate-100">No scored Reddit posts in the current window</h2>
        <p className="mt-2 max-w-2xl text-sm leading-relaxed text-slate-400">
          There is no headline score to explain yet. Missing posts are not treated as calm sentiment.
        </p>
        <Link to="/learn/panic-score" className="radar-link mt-2 text-sm font-medium text-cyan-300 hover:text-cyan-200">
          Read the methodology →
        </Link>
      </div>
    );
  }

  const insight = summarizePanicBreakdown(panic);
  const scoreTone = tone(levelToTone(panic.panic_score));
  const mixRows = sentimentRows(insight.sentiment);
  const sourceMixLabel = insight.sources
    .filter((source) => source.available)
    .map((source) => `${source.label} ${formatRatePercent(source.share)}`)
    .join(', ');
  const sentimentMixLabel = mixRows
    .map((row) => `${row.label} ${row.count} of ${insight.sentiment.total}`)
    .join(', ');

  return (
    <section
      className={`radar-panel p-5 sm:p-6 lg:p-7 ${className}`.trim()}
      aria-labelledby="panic-breakdown-title"
    >
      <div className="border-b border-slate-800/80 pb-5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-medium text-slate-400">24-hour score</span>
          {insight.sourceLead !== 'none' && (
            <span className="rounded-full border border-slate-700/80 px-2 py-0.5 text-[0.6rem] font-medium uppercase tracking-wide text-slate-400">
              {insight.sourceLead === 'market'
                ? 'Market-led'
                : insight.sourceLead === 'reddit'
                  ? 'Reddit-led'
                  : 'Mixed inputs'}
            </span>
          )}
        </div>
        <h2
          id="panic-breakdown-title"
          className="font-display mt-2 max-w-2xl text-xl font-semibold leading-snug tracking-tight text-slate-50 sm:text-2xl"
        >
          {insight.headline}
        </h2>
        <div className="mt-3 flex flex-wrap items-baseline gap-2.5">
          <span className={`radar-tabular font-display text-4xl font-semibold leading-none ${scoreTone.text}`}>
            {panic.panic_score}
          </span>
          <span className="text-sm text-slate-400">/ 100</span>
          <span className={`ml-1 rounded-full border px-2.5 py-1 text-xs font-medium ${scoreTone.border} ${scoreTone.chipBg} ${scoreTone.text}`}>
            {panic.sentiment_label}
          </span>
        </div>
        <p className="mt-3 max-w-2xl text-sm leading-relaxed text-slate-400">
          {insight.summary}
        </p>
      </div>

      <div className="mt-5 border-t border-slate-800/70 pt-5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h3 className="text-base font-semibold text-slate-100">Where the panic comes from</h3>
          <span className="text-[0.68rem] text-slate-500">Share of awarded points</span>
        </div>

        <div className="mt-3 grid gap-2">
          {insight.sources.map((source) => (
            <div
              key={source.key}
              className={`border-l-2 py-1.5 pl-3 ${
                source.isLead
                  ? source.key === 'market'
                    ? 'border-amber-400/70 bg-amber-400/[0.04]'
                    : 'border-cyan-400/70 bg-cyan-400/[0.04]'
                  : 'border-slate-800/70'
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-2 text-xs font-medium text-slate-300">
                  <span className={`h-2 w-2 shrink-0 rounded-full ${sourceDot(source)}`} aria-hidden="true" />
                  {source.label}
                </span>
                <span className="radar-tabular text-sm font-semibold text-slate-100">
                  {source.available ? formatRatePercent(source.share) : '—'}
                </span>
              </div>
              <p className="mt-1 text-xs leading-relaxed text-slate-400">
                {source.available ? `${source.points.toFixed(1)} pts · ${source.detail}` : source.detail}
              </p>
            </div>
          ))}
        </div>

        <div
          className="mt-3 flex h-2 overflow-hidden rounded-full bg-slate-800/80"
          role="img"
          aria-label={
            insight.totalPoints > 0
              ? `Contribution split: ${sourceMixLabel}`
              : 'No points awarded by any input'
          }
        >
          {insight.totalPoints > 0 &&
            insight.sources
              .filter((source) => source.available && source.share > 0)
              .map((source) => (
                <div
                  key={source.key}
                  className={`h-full ${sourceDot(source)}`}
                  style={{ width: `${Math.min(100, Math.max(0, source.share * 100))}%` }}
                />
              ))}
        </div>
        <p className="mt-2 text-xs leading-relaxed text-slate-500">
          Fear &amp; Greed is already inside the score, so this shows allocation — not independent confirmation.
        </p>
      </div>

      <div className="mt-5 border-t border-slate-800/70 pt-5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h3 className="text-base font-semibold text-slate-100">What Reddit is saying</h3>
          <span className="text-[0.68rem] text-slate-500">
            {insight.sentiment.total} scored posts · a sample, not all of Reddit
          </span>
        </div>

        <div className="mt-3 grid grid-cols-3 gap-2">
          {mixRows.map((row) => {
            const rowTone = tone(row.toneKey);
            return (
              <div key={row.key} className="rounded-lg bg-slate-900/30 p-2.5">
                <div className={`flex items-center gap-1 text-[0.62rem] font-medium uppercase tracking-wide ${rowTone.text}`}>
                  <span aria-hidden="true">{rowTone.glyph}</span>
                  {row.label}
                </div>
                <div className="radar-tabular mt-1 flex flex-wrap items-baseline gap-x-2">
                  <span className="font-display text-xl font-semibold leading-none text-slate-100">
                    {row.count}
                  </span>
                  <span className="text-[0.68rem] text-slate-400">
                    {formatRatePercent(row.share)}
                  </span>
                </div>
              </div>
            );
          })}
        </div>

        <div
          className="mt-3 flex h-1.5 overflow-hidden rounded-full bg-slate-800/80"
          role="img"
          aria-label={`Reddit sentiment mix: ${sentimentMixLabel}`}
        >
          {mixRows
            .filter((row) => row.share > 0)
            .map((row) => (
              <div
                key={row.key}
                className={`h-full ${row.barClass}`}
                style={{ width: `${Math.min(100, Math.max(0, row.share * 100))}%` }}
              />
            ))}
        </div>
        <p className="mt-2 text-xs leading-relaxed text-slate-500">
          {insight.bearishThreshold !== null
            ? `Bearish: below ${signedDecimal(insight.bearishThreshold, 2).replace('-', '−')} · Neutral: ${signedDecimal(insight.bearishThreshold, 2).replace('-', '−')} to ${signedDecimal(Math.abs(insight.bearishThreshold), 2)} · Bullish: above ${signedDecimal(Math.abs(insight.bearishThreshold), 2)}.`
            : 'Bearish: below −0.10 · Neutral: −0.10 to +0.10 · Bullish: above +0.10.'}
        </p>
        {insight.baselineShift.available ? (
          <p className="mt-2 text-xs leading-relaxed text-slate-400">
            <span
              className={
                insight.baselineShift.delta > 0
                  ? 'font-medium text-green-300'
                  : insight.baselineShift.delta < 0
                    ? 'font-medium text-red-300'
                    : 'font-medium text-slate-300'
              }
            >
              {insight.baselineShift.delta > 0
                ? `${Math.abs(insight.baselineShift.delta).toFixed(3)} above`
                : insight.baselineShift.delta < 0
                  ? `${Math.abs(insight.baselineShift.delta).toFixed(3)} below`
                  : 'Level with'}
            </span>{' '}
            the {insight.baselineShift.windowDays}-day baseline · Reddit mean {signedDecimal(insight.baselineShift.average)} vs{' '}
            {signedDecimal(insight.baselineShift.baseline)}.
          </p>
        ) : (
          <p className="mt-2 text-xs leading-relaxed text-slate-500">
            No prior {insight.baselineShift.windowDays > 7 ? `${insight.baselineShift.windowDays}-day` : '60-day'} baseline; the relative-shift input marked its fallback.
          </p>
        )}
        {(insight.activity.ratio !== null ||
          insight.activity.excludedNonMarketPosts > 0 ||
          insight.activity.sampleConfidence === 'thin') && (
          <p className="mt-1.5 text-xs leading-relaxed text-slate-500">
            {[
              insight.activity.ratio !== null &&
                `Crowd activity: ${insight.activity.ratio.toFixed(2)}× ${insight.baselineShift.windowDays}d median${insight.activity.baselineDailyPosts !== null ? ` (${insight.activity.baselineDailyPosts}/day)` : ''}`,
              insight.activity.excludedNonMarketPosts > 0 &&
                `${insight.activity.excludedNonMarketPosts} support/scam post${insight.activity.excludedNonMarketPosts === 1 ? '' : 's'} excluded`,
              insight.activity.sampleConfidence === 'thin' && 'Thin 24h sample (<20 posts)',
            ]
              .filter(Boolean)
              .join(' · ')}
          </p>
        )}
      </div>

      <div className="mt-5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h3 className="text-base font-semibold text-slate-100">All score inputs</h3>
          <span className="text-[0.68rem] text-slate-500">
            Largest contribution first · bars share a 0–{insight.sharedScale} point scale
          </span>
        </div>

        <ol className="mt-3 space-y-2">
          {insight.components.map((component, index) => {
            const points = componentPoints(component);
            const status = statusLabel(component);
            const isTop = index === 0 && points > 0;
            const width = Math.min(100, Math.max(0, (points / insight.sharedScale) * 100));
            const maxPoints =
              typeof component.max_points === 'number' && Number.isFinite(component.max_points)
                ? component.max_points
                : 0;
            return (
              <li
                key={component.key}
                className={`border-b border-slate-800/50 py-2.5 pl-3 last:border-b-0 ${
                  isTop
                    ? component.key === 'market_fear'
                      ? 'border-l-2 border-l-amber-400/70 bg-amber-400/[0.04]'
                      : 'border-l-2 border-l-cyan-400/70 bg-cyan-400/[0.04]'
                    : ''
                }`}
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="flex items-center gap-2 text-sm font-medium text-slate-200">
                        <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${componentDot(component)}`} aria-hidden="true" />
                        {component.label}
                      </span>
                      {isTop && (
                        <span className="rounded-full border border-slate-600/70 bg-slate-900/50 px-2 py-0.5 text-[0.6rem] font-medium uppercase tracking-wide text-slate-300">
                          Largest input
                        </span>
                      )}
                      {status && (
                        <span className={`rounded-full border px-2 py-0.5 text-[0.64rem] font-medium uppercase tracking-wide ${
                          status === 'Fallback'
                            ? 'border-amber-400/30 text-amber-300'
                            : 'border-slate-700 text-slate-400'
                        }`}>
                          {status}
                        </span>
                      )}
                    </div>
                    <p className="mt-0.5 text-xs leading-relaxed text-slate-400">
                      {explainPanicComponent(component, panic)}
                    </p>
                  </div>
                  <span className="radar-tabular shrink-0 text-sm font-medium text-slate-200">
                    {points.toFixed(1)}
                    <span className="font-normal text-slate-400"> / {maxPoints}</span>
                  </span>
                </div>
                <div
                  className="mt-2 h-1.5 overflow-hidden rounded-full bg-slate-800/80"
                  role="img"
                  aria-label={`${component.label}: ${points.toFixed(1)} of ${maxPoints} possible points`}
                >
                  <div
                    className={`h-full rounded-full ${
                      component.available === false ? 'bg-slate-500' : componentColor(component)
                    }`}
                    style={{ width: `${width}%` }}
                  />
                </div>
              </li>
            );
          })}
        </ol>
      </div>

      <div className="mt-5 flex flex-col gap-2 border-t border-slate-800/80 pt-4 text-xs leading-relaxed text-slate-400 sm:flex-row sm:items-center sm:justify-between">
        <span>
          Components add to the headline score. Fear &amp; Greed is an input, not an independent check.
        </span>
        {showLink && (
          <Link to="/learn/panic-score" className="radar-link shrink-0 font-medium text-cyan-300 hover:text-cyan-200">
            Methodology →
          </Link>
        )}
      </div>
    </section>
  );
};

export default PanicBreakdown;
