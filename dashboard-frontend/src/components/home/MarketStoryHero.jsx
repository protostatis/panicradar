import { Link } from 'react-router-dom';
import FreshnessChip from '../ui/FreshnessChip';
import { tone } from '../ui/tones';

export const MarketSignalCard = ({ signal }) => {
  const t = tone(signal.toneKey);
  return (
    <Link
      to={signal.to}
      className="group block rounded-2xl border border-slate-700/65 bg-slate-950/45 p-4 transition-all hover:-translate-y-0.5 hover:border-cyan-400/45 hover:bg-slate-900/70"
    >
      <div className="flex items-center justify-between gap-3">
        <span className="text-[0.68rem] font-semibold uppercase tracking-[0.18em] text-slate-500">
          {signal.label}
        </span>
        <span aria-hidden="true" className={`text-xs ${t.text}`}>
          {t.glyph}
        </span>
      </div>
      <div className="mt-2 flex items-baseline gap-1.5">
        <span className={`radar-tabular text-3xl font-semibold ${signal.value === null ? 'text-slate-500' : 'text-slate-50'}`}>
          {signal.value ?? 'Unavailable'}
        </span>
        {signal.value !== null && (
          <span className="text-sm text-slate-500">{signal.unit}</span>
        )}
      </div>
      <div className={`mt-1 text-sm font-medium ${signal.value === null ? 'text-slate-500' : t.text}`}>
        {signal.state}
      </div>
      <p className="mt-2 text-xs leading-relaxed text-slate-500">{signal.description}</p>
      <span className="mt-3 inline-block text-xs font-medium text-slate-500 transition-colors group-hover:text-cyan-300">
        How this is measured →
      </span>
    </Link>
  );
};

const MarketStoryHero = ({ story, loading = false, error = null, onRetry }) => {
  if (loading && !story?.hasCoreData) {
    return (
      <section className="radar-panel radar-panel--accent overflow-hidden p-6 sm:p-8 lg:p-10" aria-busy="true">
        <div className="grid animate-pulse gap-10 lg:grid-cols-[1.15fr_0.85fr]">
          <div>
            <div className="h-4 w-36 rounded bg-slate-800" />
            <div className="mt-6 h-12 w-full rounded bg-slate-800" />
            <div className="mt-3 h-12 w-4/5 rounded bg-slate-800" />
            <div className="mt-6 h-4 w-full rounded bg-slate-800/70" />
            <div className="mt-2 h-4 w-3/4 rounded bg-slate-800/70" />
          </div>
          <div className="grid gap-3">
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
        <div className="radar-kicker radar-kicker--tick">Live market brief</div>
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

  return (
    <section className="radar-panel radar-panel--accent relative overflow-hidden p-6 sm:p-8 lg:p-10">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_8%_0%,rgba(34,211,238,0.18),transparent_36%),radial-gradient(circle_at_94%_12%,rgba(74,222,128,0.12),transparent_32%)]"
      />
      <div className="relative grid gap-10 lg:grid-cols-[1.12fr_0.88fr] lg:items-center">
        <div>
          <div className="flex flex-wrap items-center gap-3">
            <span className="radar-kicker radar-kicker--tick">Live market brief</span>
            {story.updatedAt && (
              <FreshnessChip
                updatedAt={story.updatedAt}
                staleAfterMs={90 * 60 * 1000}
                label="Snapshot as of"
                className="hidden sm:inline-flex"
              />
            )}
          </div>
          <h1 className="font-display mt-5 max-w-3xl text-4xl font-semibold leading-[1.04] tracking-tight text-slate-50 sm:text-5xl lg:text-[3.55rem]">
            {story.headline}
          </h1>
          <p className="mt-5 max-w-2xl text-base leading-relaxed text-slate-300 sm:text-lg">
            {story.deck}
          </p>
          <div className="mt-7 flex flex-col gap-3 sm:flex-row sm:flex-wrap">
            <Link to="/dashboard" className="radar-button-primary px-6 py-3 text-sm">
              Explore the live dashboard
            </Link>
            <Link to="/news" className="radar-button-ghost px-6 py-3 text-sm">
              Read today’s briefing
            </Link>
          </div>
          <p className="mt-4 text-xs leading-relaxed text-slate-500">
            Free and no account required. Descriptive data, not a price forecast or financial advice.
          </p>
        </div>

        <div>
          <div className="mb-3 flex items-center justify-between gap-3">
            <span className="text-xs font-semibold uppercase tracking-[0.2em] text-slate-500">
              Three readings at a glance
            </span>
            <span className="hidden rounded-full border border-slate-700/70 px-2.5 py-1 text-[0.68rem] text-slate-500 sm:inline">
              Different inputs &amp; windows
            </span>
          </div>
          <div className="grid gap-3">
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
