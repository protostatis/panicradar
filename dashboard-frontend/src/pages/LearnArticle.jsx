import { useEffect, useMemo } from 'react';
import { Link, useParams } from 'react-router-dom';
import { learnPageMap, learnPages } from '../content/learnPages';
import useMarketSnapshot from '../hooks/useMarketSnapshot';
import useRouteSEO from '../hooks/useRouteSEO';
import { buildMarketStory } from '../utils/marketStory';
import { formatPoints, formatSignedPercent, formatUtcDateTime } from '../utils/format';
import PanicBreakdown from '../components/PanicBreakdown';
import { tone } from '../components/ui/tones';
import { trackEvent, GA_EVENTS } from '../utils/analytics';
import NotFound from './NotFound';

const LiveComparison = ({ summary, panic }) => {
  if (!summary && !panic) {
    return <p className="mt-3 text-sm text-slate-400">Live readings are temporarily unavailable.</p>;
  }
  const rows = [
    {
      label: 'Fear & Greed (external)',
      value: typeof summary?.fear_greed_index === 'number' ? `${summary.fear_greed_index}/100` : 'Unavailable',
      state: summary?.fear_greed_label || 'No current value',
    },
    {
      label: 'Panic Score (24h Reddit)',
      value:
        typeof panic?.panic_score === 'number' && panic.total_posts > 0
          ? `${formatPoints(panic.panic_score)}/100`
          : 'Unavailable',
      state: panic?.total_posts > 0 ? panic.sentiment_label : 'No current value',
    },
    {
      label: 'BTC price change',
      value: formatSignedPercent(summary?.btc_change_24h) || 'Unavailable',
      state: '24 hours',
    },
  ];
  return (
    <div className="mt-4 space-y-3">
      {rows.map((row) => (
        <div key={row.label} className="rounded-xl border border-slate-700/60 bg-slate-950/45 p-3.5">
          <div className="text-[0.68rem] font-semibold uppercase tracking-[0.16em] text-slate-500">
            {row.label}
          </div>
          <div className="mt-1 flex flex-wrap items-baseline justify-between gap-2">
            <span className="radar-tabular text-lg font-semibold text-slate-100">{row.value}</span>
            <span className="text-xs text-slate-400">{row.state}</span>
          </div>
        </div>
      ))}
      <p className="text-xs leading-relaxed text-slate-500">
        Different windows and inputs can disagree. Fear &amp; Greed is already one of the five Panic Score inputs, so agreement is partly by construction.
      </p>
    </div>
  );
};

const LiveAvailability = ({ summary, panic, story }) => {
  const feeds = [
    ['Reddit sentiment', summary?.sentiment_as_of],
    ['Fear & Greed / volatility', summary?.market_as_of],
    ['BTC price', summary?.price_as_of],
    ['24h panic score', panic?.as_of],
  ];
  return (
    <div className="mt-4 space-y-4">
      <div className="space-y-2.5">
        {feeds.map(([label, timestamp]) => (
          <div key={label} className="flex items-start justify-between gap-3 text-xs">
            <span className="text-slate-400">{label}</span>
            <span className="text-right text-slate-500">{formatUtcDateTime(timestamp) || 'Unavailable'}</span>
          </div>
        ))}
      </div>
      <div className="border-t border-slate-800 pt-3 text-xs leading-relaxed text-slate-500">
        {story.dataNotes.map((note) => (
          <p key={note} className="mt-1.5">{note}</p>
        ))}
      </div>
    </div>
  );
};

const LearnArticle = () => {
  const { slug } = useParams();
  const page = learnPageMap[slug];
  useRouteSEO(page ? `/learn/${slug}` : `/learn/${slug || 'not-found'}`, {
    title: page ? undefined : 'Guide not found',
    noindex: !page,
  });
  const { summary, panic, sources, loading } = useMarketSnapshot({ includeSources: true });
  const story = useMemo(
    () => buildMarketStory({ summary, panic, sources }),
    [summary, panic, sources],
  );

  useEffect(() => {
    if (page) trackEvent(GA_EVENTS.LEARN_VIEW, { slug: page.slug });
  }, [page]);

  if (!page) return <NotFound />;

  const related = page.related.map((relatedSlug) => learnPages.find((item) => item.slug === relatedSlug)).filter(Boolean);
  const t = tone('accent');

  return (
    <div className="space-y-10">
      <div>
        <Link to="/learn" className="radar-link text-sm text-slate-400 transition-colors hover:text-cyan-300">
          ← All guides
        </Link>
      </div>

      <header className="radar-panel radar-panel--accent p-6 sm:p-8 lg:p-10">
        <div className="flex flex-wrap items-center gap-3 text-xs">
          <span className="rounded-full border border-cyan-400/30 bg-cyan-400/10 px-3 py-1 font-semibold uppercase tracking-[0.16em] text-cyan-300">
            {page.category}
          </span>
          <span className="text-slate-500">{page.readTime}</span>
          <span className="text-slate-600">·</span>
          <span className="text-slate-500">Updated {page.updated}</span>
        </div>
        <h1 className="font-display mt-5 max-w-4xl text-3xl font-semibold leading-tight tracking-tight text-slate-50 sm:text-4xl lg:text-5xl">
          {page.title}
        </h1>
        <p className="mt-5 max-w-3xl text-base leading-relaxed text-slate-300 sm:text-lg">
          {page.intro}
        </p>
        <ul className="mt-7 grid gap-3 sm:grid-cols-3">
          {page.takeaways.map((takeaway) => (
            <li key={takeaway} className="flex gap-2.5 rounded-xl border border-slate-700/60 bg-slate-950/45 p-3.5 text-sm leading-relaxed text-slate-300">
              <span aria-hidden="true" className={`mt-0.5 text-xs ${t.text}`}>{t.glyph}</span>
              <span>{takeaway}</span>
            </li>
          ))}
        </ul>
      </header>

      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_380px] lg:items-start">
        <article className="radar-panel p-6 sm:p-8 lg:p-10">
          {page.sections.map((section, index) => (
            <section key={section.heading} className={index > 0 ? 'mt-9 border-t border-slate-800 pt-8' : ''}>
              <h2 className="font-display text-2xl font-semibold text-slate-50">
                {section.heading}
              </h2>
              {section.paragraphs.map((paragraph) => (
                <p key={paragraph} className="mt-4 max-w-[70ch] text-base leading-relaxed text-slate-300">
                  {paragraph}
                </p>
              ))}
              {section.bullets?.length > 0 && (
                <ul className="mt-4 space-y-2.5">
                  {section.bullets.map((item) => (
                    <li key={item} className="flex gap-3 text-sm leading-relaxed text-slate-400">
                      <span aria-hidden="true" className="mt-1.5 text-[0.6rem] text-cyan-400">◆</span>
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          ))}

          <div className="mt-10 flex flex-col gap-4 border-t border-slate-800 pt-6 sm:flex-row sm:items-center sm:justify-between">
            <p className="max-w-xl text-sm leading-relaxed text-slate-400">
              See the current readings and timestamps for yourself. Every dashboard value links back to its method.
            </p>
            <Link to="/dashboard" className="radar-button-primary shrink-0 px-5 py-3 text-sm">
              Open live dashboard
            </Link>
          </div>
        </article>

        <aside className="space-y-5 lg:sticky lg:top-24">
          {page.slug === 'panic-score' && (
            <PanicBreakdown panic={panic} loading={loading} showLink={false} />
          )}

          {page.slug === 'fear-and-greed' && (
            <div className="radar-panel p-5 sm:p-6">
              <div className="radar-kicker radar-kicker--tick">Live comparison</div>
              <h2 className="font-display mt-2 text-xl font-semibold text-slate-50">
                What the indicators say now
              </h2>
              {loading ? (
                <p className="mt-3 text-sm text-slate-400">Loading live comparison…</p>
              ) : (
                <LiveComparison summary={summary} panic={panic} />
              )}
              <Link to="/dashboard" className="radar-link mt-2 text-sm font-medium text-cyan-300 hover:text-cyan-200">
                Open dashboard →
              </Link>
            </div>
          )}

          {page.slug === 'reading-crypto-sentiment' && (
            <div className="radar-panel p-5 sm:p-6">
              <div className="radar-kicker radar-kicker--tick">Data availability</div>
              <h2 className="font-display mt-2 text-xl font-semibold text-slate-50">
                When each feed was observed
              </h2>
              {loading ? (
                <p className="mt-3 text-sm text-slate-400">Loading feed timestamps…</p>
              ) : (
                <LiveAvailability summary={summary} panic={panic} story={story} />
              )}
              <Link to="/sources" className="radar-link mt-2 text-sm font-medium text-cyan-300 hover:text-cyan-200">
                Inspect source evidence →
              </Link>
            </div>
          )}
        </aside>
      </div>

      {related.length > 0 && (
        <section className="space-y-4">
          <h2 className="font-display text-2xl font-semibold text-slate-50">Keep reading</h2>
          <div className="grid gap-5 sm:grid-cols-2">
            {related.map((item) => (
              <Link
                key={item.slug}
                to={`/learn/${item.slug}`}
                className="radar-card block p-5 transition-colors hover:border-cyan-400/40"
              >
                <div className="text-xs font-semibold uppercase tracking-[0.16em] text-cyan-300">
                  {item.category}
                </div>
                <h3 className="font-display mt-2 text-xl font-semibold text-slate-100">{item.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-slate-400">{item.description}</p>
              </Link>
            ))}
          </div>
        </section>
      )}
    </div>
  );
};

export default LearnArticle;
