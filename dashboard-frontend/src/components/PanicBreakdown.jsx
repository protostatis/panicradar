import { Link } from 'react-router-dom';
import { levelToTone, tone } from './ui/tones';

const statusLabel = (component) => {
  if (component.available !== false) return null;
  if (component.key === 'relative_shift') return 'Fallback';
  return 'Unavailable';
};

const pointsTone = (component) =>
  component.key === 'market_fear' ? 'bg-amber-400/80' : 'bg-cyan-400/85';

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
        <Link to="/learn/panic-score" className="mt-3 inline-block text-sm font-medium text-cyan-300 hover:text-cyan-200">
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
        <Link to="/learn/panic-score" className="mt-3 inline-block text-sm font-medium text-cyan-300 hover:text-cyan-200">
          Read the methodology →
        </Link>
      </div>
    );
  }

  const scoreTone = tone(levelToTone(panic.panic_score));

  return (
    <section className={`radar-panel p-5 sm:p-6 lg:p-7 ${className}`.trim()} aria-labelledby="panic-breakdown-title">
      <div className="border-b border-slate-800/80 pb-5">
        <div className="text-xs font-medium text-slate-400">24-hour score</div>
        <div className="mt-2 flex flex-wrap items-end justify-between gap-x-6 gap-y-4">
          <div>
            <h2 id="panic-breakdown-title" className="font-display text-xl font-semibold leading-snug tracking-tight text-slate-50 sm:text-2xl">
              What’s inside the Panic Score
            </h2>
            <p className="mt-1.5 text-sm text-slate-400">
              {panic.bearish_posts} bearish · {panic.bullish_posts} bullish · {panic.total_posts} scored Reddit posts
            </p>
          </div>
          <div className="flex items-baseline gap-2.5">
            <span className={`radar-tabular font-display text-4xl font-semibold leading-none ${scoreTone.text}`}>
              {panic.panic_score}
            </span>
            <span className="text-sm text-slate-400">/ 100</span>
            <span className={`ml-1 rounded-full border px-2.5 py-1 text-xs font-medium ${scoreTone.border} ${scoreTone.chipBg} ${scoreTone.text}`}>
              {panic.sentiment_label}
            </span>
          </div>
        </div>
      </div>

      <ol className="mt-5 space-y-4">
        {panic.components.map((component) => {
          const status = statusLabel(component);
          const width = Math.min(100, Math.max(0, ((component.points || 0) / component.max_points) * 100));
          return (
            <li key={component.key}>
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-medium text-slate-200">{component.label}</span>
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
                  <p className="mt-0.5 text-xs leading-relaxed text-slate-400">{component.detail}</p>
                </div>
                <span className="radar-tabular shrink-0 text-sm font-medium text-slate-200">
                  {component.points.toFixed(1)}
                  <span className="font-normal text-slate-400"> / {component.max_points}</span>
                </span>
              </div>
              <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-slate-800/80" aria-hidden="true">
                <div
                  className={`h-full rounded-full ${
                    component.available === false
                      ? 'bg-slate-500'
                      : pointsTone(component)
                  }`}
                  style={{ width: `${width}%` }}
                />
              </div>
            </li>
          );
        })}
      </ol>

      <div className="mt-5 flex flex-col gap-2 border-t border-slate-800/80 pt-4 text-xs leading-relaxed text-slate-400 sm:flex-row sm:items-center sm:justify-between">
        <span>
          Components add to the headline score. Fear &amp; Greed is an input, not an independent check.
        </span>
        {showLink && (
          <Link to="/learn/panic-score" className="shrink-0 font-medium text-cyan-300 hover:text-cyan-200">
            Methodology →
          </Link>
        )}
      </div>
    </section>
  );
};

export default PanicBreakdown;
