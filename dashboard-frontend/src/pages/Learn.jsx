import { useMemo } from 'react';
import { Link } from 'react-router-dom';
import useMarketSnapshot from '../hooks/useMarketSnapshot';
import useRouteSEO from '../hooks/useRouteSEO';
import { learnPages } from '../content/learnPages';
import { buildMarketStory } from '../utils/marketStory';
import { MarketSignalCard } from '../components/home/MarketStoryHero';
import { trackEvent, GA_EVENTS } from '../utils/analytics';

const CHECKLIST = [
  ['What is measured?', 'Posts from a forum, a market-wide index, and a price move are different populations.'],
  ['What window?', 'A 24-hour score, a seven-day baseline, and a four-hour move never describe the same period.'],
  ['What scale?', 'A 0–100 index, a -1 to +1 sentiment value, and a share of posts are not interchangeable.'],
  ['Is it present?', 'Missing data is not a neutral reading. Check timestamps before comparing values.'],
];

const Learn = () => {
  useRouteSEO('/learn');
  const { summary, panic, sources, loading } = useMarketSnapshot({ includeSources: true });
  const story = useMemo(
    () => buildMarketStory({ summary, panic, sources }),
    [summary, panic, sources],
  );

  return (
    <div className="space-y-12 sm:space-y-16">
      <header className="radar-panel radar-panel--accent p-6 sm:p-8">
        <div className="grid gap-8 lg:grid-cols-[2fr_1fr] lg:items-start">
          <div>
            <div className="radar-kicker radar-kicker--tick">Crypto sentiment, explained</div>
            <h1 className="font-display mt-4 max-w-4xl text-3xl font-semibold leading-tight tracking-tight text-slate-50 sm:text-4xl lg:text-[2.75rem]">
              Learn what a crypto fear number actually measures
            </h1>
            <p className="mt-5 max-w-3xl text-base leading-relaxed text-slate-400 sm:text-lg">
              Short guides to the Panic Score, Fear &amp; Greed, and the questions worth asking before trusting any crowd indicator. Every live value stays tied to its inputs and timestamp.
            </p>
            <div className="mt-7 flex flex-wrap gap-3">
              <Link to="/dashboard" className="radar-button-primary px-6 py-3 text-sm">
                Open the live dashboard
              </Link>
              <Link to="/learn/panic-score" className="radar-button-ghost px-6 py-3 text-sm">
                Start with the Panic Score guide
              </Link>
            </div>
          </div>

          <aside className="border-t border-slate-800/70 pt-5 lg:border-l lg:border-t-0 lg:pl-7 lg:pt-0">
            <div className="radar-kicker">What the guides cover</div>
            <ul className="mt-3 space-y-2.5 text-sm leading-relaxed text-slate-400">
              <li className="flex gap-2"><span aria-hidden="true" className="text-cyan-400">•</span><span><span className="text-slate-200">Panic Score:</span> five capped inputs and their limits.</span></li>
              <li className="flex gap-2"><span aria-hidden="true" className="text-cyan-400">•</span><span><span className="text-slate-200">Fear &amp; Greed:</span> the external index and its overlap with the score.</span></li>
              <li className="flex gap-2"><span aria-hidden="true" className="text-cyan-400">•</span><span><span className="text-slate-200">Source evidence:</span> samples, labels, and what they cannot prove.</span></li>
            </ul>
          </aside>
        </div>
      </header>

      <section id="guides" className="scroll-mt-24 space-y-6">
        <div>
          <div className="radar-kicker">Guides</div>
          <h2 className="font-display mt-2 text-2xl font-semibold text-slate-50 sm:text-3xl">
            Pick the question you’re asking
          </h2>
        </div>
        <div className="grid gap-5 md:grid-cols-3">
          {learnPages.map((page) => (
            <Link
              key={page.slug}
              to={`/learn/${page.slug}`}
              onClick={() => trackEvent(GA_EVENTS.LEARN_ARTICLE_CLICK, { slug: page.slug })}
              className="radar-panel group flex h-full flex-col p-6 transition-all hover:-translate-y-0.5 hover:border-cyan-400/45"
            >
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-[0.18em] text-cyan-300">
                  {page.category}
                </span>
                <span className="text-xs text-slate-500">{page.readTime}</span>
              </div>
              <h3 className="font-display mt-4 text-2xl font-semibold leading-snug text-slate-100">
                {page.title}
              </h3>
              <p className="mt-3 flex-1 text-sm leading-relaxed text-slate-400">
                {page.description}
              </p>
              <span className="radar-link mt-auto border-t border-slate-800 pt-3 text-sm font-medium text-cyan-300 group-hover:text-cyan-200">
                Read the guide →
              </span>
            </Link>
          ))}
        </div>
      </section>

      <section className="grid gap-5 lg:grid-cols-[2fr_1fr] lg:items-start">
        <div className="radar-panel p-6 sm:p-8">
          <div className="radar-kicker radar-kicker--tick">Four-question checklist</div>
          <h2 className="font-display mt-2 text-2xl font-semibold text-slate-50">
            Before trusting a sentiment number
          </h2>
          <div className="mt-6 grid gap-5 sm:grid-cols-2">
            {CHECKLIST.map(([question, answer], index) => (
              <div key={question}>
                <div className="font-mono text-xs text-cyan-300">0{index + 1}</div>
                <h3 className="mt-2 text-base font-semibold text-slate-100">{question}</h3>
                <p className="mt-1 text-sm leading-relaxed text-slate-400">{answer}</p>
              </div>
            ))}
          </div>
        </div>
        <div className="radar-panel p-6 sm:p-8">
          <div className="flex items-center justify-between gap-3">
            <div className="radar-kicker">Live example</div>
            {loading && <span className="text-xs text-slate-500">Loading…</span>}
          </div>
          <h2 className="font-display mt-2 text-2xl font-semibold text-slate-50">
            Three readings, side by side
          </h2>
          <div className="mt-5 grid gap-3">
            {story.signals.map((signal) => (
              <MarketSignalCard key={signal.key} signal={signal} />
            ))}
          </div>
        </div>
      </section>
    </div>
  );
};

export default Learn;
