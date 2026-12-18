import { Link } from 'react-router-dom';
import Panel from './ui/Panel';

const WhyReadingsDiffer = ({ story }) => {
  if (!story?.whyPoints?.length) return null;
  // The non-independence caveat lives once in the aside; keep the remaining
  // explanation points so the same warning is not repeated in two columns.
  const points = story.whyPoints.filter((point) => !point.title.toLowerCase().includes('not independent'));
  const pointGrid = points.length === 2 ? 'sm:grid-cols-2' : 'sm:grid-cols-3';
  return (
    <section aria-labelledby="why-readings-differ" className="space-y-5">
      <div>
        <div className="radar-kicker radar-kicker--tick">Read behind the number</div>
        <h2 id="why-readings-differ" className="font-display mt-3 text-2xl font-semibold tracking-tight text-slate-50 sm:text-3xl">
          Why these signals don’t always agree
        </h2>
      </div>

      <div className={`grid gap-5 lg:items-start ${story.topDriver ? 'lg:grid-cols-[2fr_1fr]' : ''}`}>
        {story.topDriver && (
          <Panel accent pad="lg">
            <div className="rounded-2xl border border-cyan-400/25 bg-cyan-400/[0.06] p-4 sm:p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-semibold uppercase tracking-[0.18em] text-cyan-300">
                  Largest contributor to the Panic Score
                </span>
                <span className="radar-tabular text-sm font-semibold text-slate-200">
                  {story.topDriver.points} / {story.topDriver.max_points} pts
                </span>
              </div>
              <div className="mt-2 flex flex-wrap items-baseline gap-x-3 gap-y-1">
                <span className="font-display text-xl font-semibold text-slate-50">
                  {story.topDriver.label}
                </span>
                {story.topDriver.available === false && (
                  <span className="rounded-full border border-amber-400/30 px-2 py-0.5 text-[0.68rem] text-amber-300">
                    Fallback or unavailable input
                  </span>
                )}
              </div>
              <p className="mt-1.5 text-sm leading-relaxed text-slate-400">
                {story.topDriver.detail}
              </p>
              <Link
                to="/learn/panic-score"
                className="radar-link mt-2 text-sm font-medium text-cyan-300 hover:text-cyan-200"
              >
                See all five inputs →
              </Link>
            </div>
          </Panel>
        )}

        <Panel pad="lg">
          <div className="text-xs font-semibold uppercase tracking-[0.2em] text-slate-500">
            Important caveat
          </div>
          <p className="font-display mt-3 text-lg font-semibold leading-snug text-slate-100">
            {story.divergenceCaveat}
          </p>
          <details className="group mt-4 border-t border-slate-800 pt-3">
            <summary className="radar-link cursor-pointer list-none text-xs font-medium text-slate-400 transition-colors hover:text-slate-200 [&::-webkit-details-marker]:hidden">
              Data notes &amp; timestamps
              <span aria-hidden="true" className="text-sm font-normal leading-none transition-transform group-open:rotate-45">+</span>
            </summary>
            <div className="mt-2 space-y-2">
              {story.dataNotes.map((note) => (
                <p key={note} className="flex gap-2 text-xs leading-relaxed text-slate-500">
                  <span aria-hidden="true" className="text-cyan-400">•</span>
                  <span>{note}</span>
                </p>
              ))}
            </div>
          </details>
          <div className="mt-4 flex flex-wrap gap-x-4 text-sm">
            <Link to="/learn" className="radar-link font-medium text-cyan-300 hover:text-cyan-200">
              Start learning →
            </Link>
            <Link to="/sources" className="radar-link font-medium text-slate-400 hover:text-slate-200">
              Inspect source evidence
            </Link>
          </div>
        </Panel>
      </div>

      {points.length > 0 && (
        <div className={`grid gap-5 ${pointGrid}`}>
          {points.map((point, index) => (
            <div key={point.title} className="border-t border-slate-800/70 pt-4">
              <div className="mb-2 flex h-7 w-7 items-center justify-center rounded-lg border border-slate-700 bg-slate-900/80 font-mono text-xs text-cyan-300">
                {index + 1}
              </div>
              <h3 className="text-base font-semibold text-slate-100">{point.title}</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-slate-400">{point.text}</p>
            </div>
          ))}
        </div>
      )}
    </section>
  );
};

export default WhyReadingsDiffer;
