import { Link } from 'react-router-dom';
import Panel from '../ui/Panel';
import { formatCalendarDate } from '../../utils/format';

const scoreBadgeClass = (tone) => {
  if (tone === 'bear') return 'border-red-400/35 bg-red-500/10 text-red-300';
  if (tone === 'bull') return 'border-emerald-400/35 bg-emerald-500/10 text-emerald-300';
  return 'border-slate-700 bg-slate-900/70 text-slate-300';
};

const formatSignedScore = (value) =>
  `${value > 0 ? '+' : ''}${value.toFixed(3)}`;

const LiveEvidenceSection = ({ briefing, posts = [], excludedCount = 0 }) => {
  const hasBriefing = Boolean(briefing?.lead || briefing?.leadSignal);
  const hasPosts = Array.isArray(posts) && posts.length > 0;
  if (!hasBriefing && !hasPosts) return null;

  const dateLabel = formatCalendarDate(briefing?.date);
  const lead = briefing?.leadSignal;

  return (
    <section aria-labelledby="live-evidence-title" className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="radar-kicker radar-kicker--tick">Inspect the evidence</div>
          <h2 id="live-evidence-title" className="font-display mt-3 text-2xl font-semibold tracking-tight text-slate-50 sm:text-3xl">
            What’s actually driving today’s scan
          </h2>
        </div>
        {dateLabel && (
          <span className="text-xs text-slate-500">{dateLabel}</span>
        )}
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Panel accent pad="lg" className="flex flex-col">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-semibold uppercase tracking-[0.2em] text-cyan-300">
              Today’s briefing lead
            </span>
            {briefing?.signalCount > 0 && (
              <span className="rounded-full border border-slate-700/80 px-2.5 py-0.5 text-[0.68rem] text-slate-400">
                {briefing.signalCount} tracked signal{briefing.signalCount === 1 ? '' : 's'}
              </span>
            )}
          </div>

          {hasBriefing ? (
            <>
              <h3 className="font-display mt-3 text-xl font-semibold leading-snug text-slate-50">
                {lead?.url ? (
                  <a
                    href={lead.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="transition-colors hover:text-cyan-200"
                  >
                    {lead.headline}
                  </a>
                ) : (
                  lead?.headline || briefing.lead
                )}
              </h3>
              {lead?.source && (
                <div className="mt-1.5 text-xs font-medium text-slate-500">
                  Source: {lead.source}
                </div>
              )}
              {(lead?.whyInteresting || briefing.summary) && (
                <p className="mt-3 text-sm leading-relaxed text-slate-400">
                  {lead?.whyInteresting || briefing.summary}
                </p>
              )}
              {briefing.hooks?.length > 0 && (
                <ul className="mt-4 space-y-2 border-t border-slate-800/70 pt-3">
                  {briefing.hooks.slice(0, 2).map((hook) => (
                    <li key={hook} className="flex gap-2.5 text-xs leading-relaxed text-slate-400">
                      <span aria-hidden="true" className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-cyan-400/70" />
                      <span>{hook}</span>
                    </li>
                  ))}
                </ul>
              )}
            </>
          ) : (
            <p className="mt-3 text-sm leading-relaxed text-slate-400">
              Today’s daily briefing is refreshing. Check the news desk for the latest sourced signals.
            </p>
          )}

          <div className="mt-auto pt-5">
            <Link to="/news" className="radar-link text-sm font-medium text-cyan-300 hover:text-cyan-200">
              Read full briefing →
            </Link>
          </div>
        </Panel>

        <Panel pad="lg" className="flex flex-col">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-semibold uppercase tracking-[0.2em] text-slate-400">
              Posts behind the score
            </span>
            <span className="text-[0.68rem] text-slate-500">
              Qwen3-scored · market subs only
            </span>
          </div>

          {hasPosts ? (
            <ul className="mt-3 divide-y divide-slate-800/70">
              {posts.map((post) => (
                <li key={post.id} className="py-3 first:pt-1 last:pb-1">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <span className="font-mono text-[0.7rem] text-slate-500">
                        r/{post.subreddit}
                      </span>
                      <p className="mt-0.5 text-sm leading-snug text-slate-200">
                        {post.url ? (
                          <a
                            href={post.url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="transition-colors hover:text-cyan-200"
                          >
                            {post.title}
                          </a>
                        ) : (
                          post.title
                        )}
                      </p>
                    </div>
                    <span
                      className={`radar-tabular shrink-0 rounded-full border px-2 py-0.5 text-[0.7rem] font-medium ${scoreBadgeClass(post.tone)}`}
                    >
                      {formatSignedScore(post.score)}
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-3 text-sm leading-relaxed text-slate-400">
              Live scored Reddit posts are temporarily unavailable.
            </p>
          )}

          <div className="mt-auto flex flex-wrap items-center justify-between gap-2 border-t border-slate-800/70 pt-3">
            <span className="text-xs text-slate-500">
              {excludedCount > 0
                ? `${excludedCount} support/scam post${excludedCount === 1 ? '' : 's'} filtered out.`
                : 'Exchange-support, scam, and tax subs excluded.'}
            </span>
            <Link to="/dashboard#feed" className="radar-link text-sm font-medium text-cyan-300 hover:text-cyan-200">
              Inspect full live feed →
            </Link>
          </div>
        </Panel>
      </div>
    </section>
  );
};

export default LiveEvidenceSection;
