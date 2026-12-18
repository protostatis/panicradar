import { useMemo } from 'react';
import { Link } from 'react-router-dom';
import useMarketSnapshot from '../hooks/useMarketSnapshot';
import useRouteSEO from '../hooks/useRouteSEO';
import { buildMarketStory } from '../utils/marketStory';
import { trackEvent, GA_EVENTS } from '../utils/analytics';
import MarketStoryHero from '../components/home/MarketStoryHero';
import TodaysBriefing from '../components/home/TodaysBriefing';
import MethodPrinciples from '../components/home/MethodPrinciples';
import WhyReadingsDiffer from '../components/WhyReadingsDiffer';

const TELEGRAM_URL = 'https://t.me/PanicRadarAlerts';

const Landing = () => {
  useRouteSEO('/');
  const { summary, panic, sources, briefing, loading, error, reload } = useMarketSnapshot({
    includeSources: true,
    includeBriefing: true,
  });

  const story = useMemo(
    () => buildMarketStory({ summary, panic, sources, briefing: null }),
    [summary, panic, sources],
  );
  const briefingData = useMemo(
    () =>
      briefing
        ? {
            date: briefing.date,
            lead: briefing.top_3_hooks?.[0] || briefing.signals?.[0]?.headline || null,
            summary: briefing.summary || null,
            hooks: (briefing.top_3_hooks || []).slice(1, 3),
            signalCount: briefing.signals?.length || 0,
          }
        : null,
    [briefing],
  );

  return (
    <div className="space-y-16 sm:space-y-20">
      <MarketStoryHero story={story} loading={loading} error={error} onRetry={reload} />

      <WhyReadingsDiffer story={story} />

      <TodaysBriefing briefing={briefingData} />

      <section className="flex flex-col items-start justify-between gap-4 border-y border-slate-800/70 py-6 sm:flex-row sm:items-center">
        <div>
          <div className="radar-kicker">New to the numbers?</div>
          <p className="mt-1.5 max-w-2xl text-sm leading-relaxed text-slate-400">
            Three plain-English guides explain the Panic Score, Fear &amp; Greed, and how to read source evidence.
          </p>
        </div>
        <Link to="/learn" className="radar-button-ghost shrink-0 px-5 py-2.5 text-sm">
          Read the guides →
        </Link>
      </section>

      <MethodPrinciples />

      <section className="radar-reveal py-6 text-center sm:py-10">
        <div className="radar-kicker radar-kicker--tick">One place to look</div>
        <h2 className="font-display mx-auto mt-4 max-w-3xl text-3xl font-semibold tracking-tight text-slate-50 sm:text-4xl">
          See what the crowd is doing—and why the number looks that way.
        </h2>
        <p className="mx-auto mt-4 max-w-2xl text-sm leading-relaxed text-slate-400 sm:text-base">
          Check the live dashboard, read the sourced daily briefing, or follow changes through Telegram. No account is needed.
        </p>
        <div className="mt-8 flex flex-col items-center justify-center gap-3 sm:flex-row">
          <Link
            to="/dashboard"
            onClick={() => trackEvent(GA_EVENTS.CTA_CLICK, { label: 'bottom_view_dashboard' })}
            className="radar-button-primary px-8 py-3 text-base"
          >
            Open the live dashboard
          </Link>
          <a
            href={TELEGRAM_URL}
            target="_blank"
            rel="noopener noreferrer"
            onClick={() => trackEvent(GA_EVENTS.TELEGRAM_CLICK, { label: 'bottom_telegram' })}
            className="radar-button-ghost px-8 py-3 text-base"
          >
            Get Telegram alerts
          </a>
        </div>
        <p className="mt-4 text-xs text-slate-500">Informational data, not financial advice.</p>
      </section>
    </div>
  );
};

export default Landing;
