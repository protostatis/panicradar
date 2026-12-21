import { Link } from 'react-router-dom';
import FreshnessChip from '../ui/FreshnessChip';
import { tone } from '../ui/tones';
import { formatRatePercent } from '../../utils/format';

const regimePillClass = (regime) => {
  if (regime === 'acute_panic') return 'border-red-400/40 bg-red-500/10 text-red-200';
  if (regime === 'elevated_stress') return 'border-amber-400/40 bg-amber-500/10 text-amber-200';
  if (regime === 'quiet_fear') return 'border-cyan-400/40 bg-cyan-500/10 text-cyan-200';
  if (regime === 'divergent_calm') return 'border-sky-400/40 bg-sky-500/10 text-sky-200';
  return 'border-slate-700/80 bg-slate-900/60 text-slate-300';
};

export const MarketSignalCard = ({ signal }) => {
  const t = tone(signal.toneKey);
  const delta = typeof signal.delta24h === 'number' && Number.isFinite(signal.delta24h)
    ? signal.delta24h
    : null;
  return (
    <Link
      to={signal.to}
      className="group flex h-full flex-col rounded-2xl border border-slate-700/65 bg-slate-950/45 p-4 transition-all hover:-translate-y-0.5 hover:border-cyan-400/45 hover:bg-slate-900/70"
    >
      <div className="flex items-center justify-between gap-3">
        <span className="text-[0.68rem] font-semibold uppercase tracking-[0.18em] text-slate-500">
          {signal.label}
        </span>
        <span aria-hidden="true" className={`text-xs ${t.text}`}>
          {t.glyph}
        </span>
      </div>
      <div className="mt-2 flex flex-wrap items-baseline gap-1.5">
        <span className={`radar-tabular text-3xl font-semibold ${signal.value === null ? 'text-slate-500' : 'text-slate-50'}`}>
          {signal.value ?? 'Unavailable'}
        </span>
        {signal.value !== null && (
          <span className="text-sm text-slate-500">{signal.unit}</span>
        )}
        {delta !== null && (
          <span
            className={`radar-tabular ml-auto rounded-full border px-2 py-0.5 text-[0.66rem] font-medium ${
              delta > 0
                ? 'border-red-400/30 bg-red-500/10 text-red-300'
                : delta < 0
                  ? 'border-emerald-400/30 bg-emerald-500/10 text-emerald-300'
                  : 'border-slate-700 bg-slate-900/60 text-slate-400'
            }`}
          >
            {delta > 0 ? `+${delta.toFixed(1)}` : delta.toFixed(1)} 24h
          </span>
        )}
      </div>
      <div className={`mt-1 text-sm font-medium ${signal.value === null ? 'text-slate-500' : t.text}`}>
        {signal.state}
      </div>
      <p className="mt-2 text-xs leading-relaxed text-slate-500">{signal.description}</p>
      <span className="mt-auto pt-3 text-xs font-medium text-slate-500 transition-colors group-hover:text-cyan-300">
        How this is measured →
      </span>
    </Link>
  );
};

const MarketStoryHero = ({ story, loading = false, error = null, onRetry }) => {
  if (loading && !story?.hasCoreData) {
    return (
      <section className="radar-panel radar-panel--accent overflow-hidden p-6 sm:p-8" aria-busy="true">
        <div className="animate-pulse">
          <div className="h-4 w-36 rounded bg-slate-800" />
          <div className="mt-5 h-11 w-full rounded bg-slate-800 sm:w-4/5" />
          <div className="mt-3 h-11 w-3/5 rounded bg-slate-800" />
          <div className="mt-5 h-4 w-full rounded bg-slate-800/70" />
          <div className="mt-2 h-4 w-3/4 rounded bg-slate-800/70" />
          <div className="mt-6 h-12 w-full rounded-xl bg-slate-900/80" />
          <div className="mt-6 grid gap-3 md:grid-cols-3">
            {[0, 1, 2].map((i) => (
              <div key={i} className="h-28 rounded-2xl bg-slate-900/80" />
            ))}
          </div>
        </div>
      </section>
    );
  }

  if (!story.hasCoreData) {
    return (
      <section className="radar-panel radar-panel--accent overflow-hidden p-6 sm:p-8 lg:p-10">
        <div className="radar-kicker radar-kicker--tick">Live crowd read</div>
        <h1 className="font-display mt-4 max-w-3xl text-4xl font-semibold leading-[1.04] tracking-tight text-slate-50 sm:text-5xl">
          {story.headline}
        </h1>
        <p className="mt-5 max-w-2xl text-base leading-relaxed text-slate-400 sm:text-lg">
          {error || story.deck}
        </p>
        <div className="mt-7 flex flex-wrap gap-3">
          {onRetry && (
            <button type="button" onClick={onRetry} className="radar-button-primary px-6 py-3 text-sm">
              Try again
            </button>
          )}
          <Link to="/learn/reading-crypto-sentiment" className="radar-button-ghost px-6 py-3 text-sm">
            How to read the data
          </Link>
        </div>
      </section>
    );
  }

  const split = story.driverSplit;
  const market = story.marketStrip;
  const activity = story.activity;

  return (
    <section className="radar-panel radar-panel--accent relative overflow-hidden p-5 sm:p-7" aria-labelledby="market-story-title">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_8%_0%,rgba(34,211,238,0.18),transparent_36%),radial-gradient(circle_at_94%_12%,rgba(74,222,128,0.12),transparent_32%)]"
      />
      <div className="relative">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="radar-kicker radar-kicker--tick">Live crowd read</span>
            {activity?.regimeLabel && (
              <span className={`rounded-full border px-2.5 py-0.5 text-[0.68rem] font-semibold tracking-wide ${regimePillClass(activity.regime)}`}>
                {activity.regimeLabel}
              </span>
            )}
            {story.updatedAt && (
              <FreshnessChip
                updatedAt={story.updatedAt}
                staleAfterMs={90 * 60 * 1000}
                label="As of"
                className="inline-flex"
              />
            )}
          </div>

          {market?.btcPrice && (
            <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 rounded-full border border-slate-700/65 bg-slate-950/60 px-3 py-1 text-xs text-slate-300">
              <span className="font-semibold text-slate-100">BTC {market.btcPrice}</span>
              {market.change24Text && (
                <span className={`radar-tabular font-medium ${
                  market.change24 > 0 ? 'text-emerald-300' : market.change24 < 0 ? 'text-red-300' : 'text-slate-400'
                }`}>
                  {market.change24Text} 24h
                </span>
              )}
              {market.change7Text && (
                <span className="radar-tabular text-slate-500">
                  {market.change7Text} 7d
                </span>
              )}
              {market.volatility24h && (
                <span className="radar-tabular text-slate-400 sm:border-l sm:border-slate-700/70 sm:pl-2.5">
                  Vol {market.volatility24h}%
                </span>
              )}
            </div>
          )}
        </div>

        <h1 id="market-story-title" className="font-display mt-4 max-w-4xl text-3xl font-semibold leading-[1.08] tracking-tight text-slate-50 sm:text-4xl lg:text-[2.6rem]">
          {story.headline}
        </h1>
        <p className="mt-4 max-w-3xl text-base leading-relaxed text-slate-300 sm:text-lg">
          {story.deck}
        </p>

        {split && split.totalPoints > 0 && (
          <div className="mt-5 max-w-3xl rounded-xl border border-slate-700/60 bg-slate-950/50 px-4 py-3">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
                <span className="flex items-center gap-1.5 text-slate-300">
                  <span className="h-2 w-2 rounded-full bg-amber-400" aria-hidden="true" />
                  Market Fear: <strong className="radar-tabular font-semibold text-slate-100">{split.marketPoints.toFixed(1)} pts</strong>
                  <span className="text-slate-500">({formatRatePercent(split.marketShare)})</span>
                </span>
                <span className="flex items-center gap-1.5 text-slate-300">
                  <span className="h-2 w-2 rounded-full bg-cyan-400" aria-hidden="true" />
                  Reddit Crowd: <strong className="radar-tabular font-semibold text-slate-100">{split.redditPoints.toFixed(1)} pts</strong>
                  <span className="text-slate-500">({formatRatePercent(split.redditShare)})</span>
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-2 text-[0.68rem] text-slate-400">
                {activity?.excludedNonMarketPosts > 0 && (
                  <span>{activity.excludedNonMarketPosts} support/scam excluded</span>
                )}
                {activity?.sampleConfidence === 'thin' && (
                  <span className="rounded-full border border-amber-400/35 bg-amber-500/10 px-2 py-0.5 text-amber-200">
                    Thin sample (&lt;20)
                  </span>
                )}
              </div>
            </div>
            <div
              className="mt-2.5 flex h-2 overflow-hidden rounded-full bg-slate-800/80"
              role="img"
              aria-label={`Score X-Ray: Market Fear ${formatRatePercent(split.marketShare)}, Reddit Crowd ${formatRatePercent(split.redditShare)}`}
            >
              {split.marketShare > 0 && (
                <div
                  className="h-full bg-amber-400"
                  style={{ width: `${Math.min(100, Math.max(0, split.marketShare * 100))}%` }}
                />
              )}
              {split.redditShare > 0 && (
                <div
                  className="h-full bg-cyan-400"
                  style={{ width: `${Math.min(100, Math.max(0, split.redditShare * 100))}%` }}
                />
              )}
            </div>
          </div>
        )}

        <div className="mt-5 flex flex-col gap-3 sm:flex-row sm:flex-wrap">
          <Link to="/dashboard" className="radar-button-primary px-6 py-2.5 text-sm">
            Explore the live dashboard
          </Link>
          <Link to="/news" className="radar-button-ghost px-6 py-2.5 text-sm">
            Read today’s briefing
          </Link>
        </div>
        <p className="mt-2.5 text-xs leading-relaxed text-slate-500">
          Free and no account required. Descriptive data, not a price forecast or financial advice.
        </p>

        <div className="mt-5 border-t border-slate-800/70 pt-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
            <span className="text-xs font-semibold uppercase tracking-[0.2em] text-slate-500">
              Three readings at a glance
            </span>
            <span className="rounded-full border border-slate-700/70 px-2.5 py-1 text-[0.68rem] text-slate-500">
              Market-discussion filter active
            </span>
          </div>
          <div className="grid gap-3 md:grid-cols-3">
            {story.signals.map((signal) => (
              <MarketSignalCard key={signal.key} signal={signal} />
            ))}
          </div>
        </div>
      </div>
    </section>
  );
};

export default MarketStoryHero;
