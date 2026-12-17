import { Link } from 'react-router-dom';
import Panel from './ui/Panel';

const WhyReadingsDiffer = ({ story }) => {
  if (!story?.whyPoints?.length) return null;
  return (
    <section aria-labelledby="why-readings-differ">
      <div className="grid gap-5 lg:grid-cols-[1.25fr_0.75fr]">
        <Panel accent pad="lg">
          <div className="radar-kicker radar-kicker--tick">Read behind the number</div>
          <h2 id="why-readings-differ" className="font-display mt-3 text-2xl font-semibold tracking-tight text-slate-50 sm:text-3xl">
            Why these signals don’t always agree
          </h2>

          {story.topDriver && (
            <div className="mt-5 rounded-2xl border border-cyan-400/25 bg-cyan-400/[0.06] p-4 sm:p-5">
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
                className="mt-3 inline-block text-sm font-medium text-cyan-300 hover:text-cyan-200"
              >
                See all five inputs →
              </Link>
            </div>
          )}

          <div className="mt-6 grid gap-5 sm:grid-cols-3">
            {story.whyPoints.map((point, index) => (
              <div key={point.title}>
                <div className="mb-2 flex h-7 w-7 items-center justify-center rounded-lg border border-slate-700 bg-slate-900/80 font-mono text-xs text-cyan-300">
                  {index + 1}
                </div>
                <h3 className="text-sm font-semibold text-slate-100">{point.title}</h3>
                <p className="mt-1.5 text-sm leading-relaxed text-slate-400">{point.text}</p>
              </div>
            ))}
          </div>
        </Panel>

        <Panel pad="lg">
          <div className="text-xs font-semibold uppercase tracking-[0.2em] text-slate-500">
            Important caveat
          </div>
          <p className="font-display mt-3 text-xl font-semibold leading-snug text-slate-100">
            {story.divergenceCaveat}
          </p>
          <div className="mt-5 space-y-2 border-t border-slate-800 pt-4">
            {story.dataNotes.map((note) => (
              <p key={note} className="flex gap-2 text-xs leading-relaxed text-slate-500">
                <span aria-hidden="true" className="text-cyan-400">•</span>
                <span>{note}</span>
              </p>
            ))}
          </div>
          <div className="mt-5 flex flex-wrap gap-x-4 gap-y-2 text-sm">
            <Link to="/learn" className="font-medium text-cyan-300 hover:text-cyan-200">
              Start learning →
            </Link>
            <Link to="/sources" className="font-medium text-slate-400 hover:text-slate-200">
              Inspect source evidence
            </Link>
          </div>
        </Panel>
      </div>
    </section>
  );
};

export default WhyReadingsDiffer;
