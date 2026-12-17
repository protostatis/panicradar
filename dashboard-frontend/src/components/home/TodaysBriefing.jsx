import { Link } from 'react-router-dom';
import { formatCalendarDate } from '../../utils/format';

const TodaysBriefing = ({ briefing }) => {
  if (!briefing?.lead) return null;
  const dateLabel = formatCalendarDate(briefing.date);
  return (
    <section className="radar-panel overflow-hidden p-6 sm:p-8 lg:p-10" aria-labelledby="todays-briefing-title">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_85%_0%,rgba(16,185,129,0.14),transparent_32%)]"
      />
      <div className="relative grid gap-8 lg:grid-cols-[1.25fr_0.75fr] lg:items-end">
        <div>
          <div className="radar-kicker radar-kicker--tick">
            {dateLabel ? `${dateLabel} · Daily briefing` : 'Daily briefing'}
          </div>
          <h2 id="todays-briefing-title" className="font-display mt-3 max-w-3xl text-2xl font-semibold leading-snug tracking-tight text-slate-50 sm:text-3xl">
            {briefing.lead}
          </h2>
          {briefing.summary && (
            <p className="mt-4 max-w-3xl text-sm leading-relaxed text-slate-400 sm:text-base">
              {briefing.summary}
            </p>
          )}
          <div className="mt-6 flex flex-wrap items-center gap-4">
            <Link to="/news" className="radar-button-primary px-6 py-3 text-sm">
              Read the full briefing
            </Link>
            <span className="text-xs text-slate-500">
              {briefing.signalCount} signals · sources linked in each story
            </span>
          </div>
        </div>

        {briefing.hooks?.length > 0 && (
          <div className="space-y-3">
            <div className="text-xs font-semibold uppercase tracking-[0.2em] text-slate-500">
              Also in today’s scan
            </div>
            {briefing.hooks.map((hook, index) => (
              <Link
                key={hook}
                to="/news#signals"
                className="group flex items-start gap-3 rounded-2xl border border-slate-700/65 bg-slate-950/45 p-4 transition-colors hover:border-cyan-400/40"
              >
                <span className="font-mono text-xs text-cyan-300">0{index + 2}</span>
                <span className="text-sm leading-snug text-slate-300 group-hover:text-slate-100">
                  {hook}
                </span>
              </Link>
            ))}
          </div>
        )}
      </div>
    </section>
  );
};

export default TodaysBriefing;
