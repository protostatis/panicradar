import { useMemo } from 'react';
import { Link } from 'react-router-dom';
import useMarketSnapshot from '../hooks/useMarketSnapshot';
import useRouteSEO from '../hooks/useRouteSEO';
import { buildMarketStory } from '../utils/marketStory';
import { trackEvent, GA_EVENTS } from '../utils/analytics';
import MarketStoryHero from '../components/home/MarketStoryHero';
import LiveEvidenceSection from '../components/home/LiveEvidenceSection';
import MethodPrinciples from '../components/home/MethodPrinciples';
import Panel from '../components/ui/Panel';

const TELEGRAM_URL = 'https://t.me/PanicRadarAlerts';

const Landing = () => {
  useRouteSEO('/');
  const { summary, panic, sources, briefing, recentPosts, loading, error, reload } =
    useMarketSnapshot({
      includeSources: true,
      includeBriefing: true,
      includePosts: true,
    });

  const story = useMemo(
    () => buildMarketStory({ summary, panic, sources, briefing, recentPosts }),
    [summary, panic, sources, briefing, recentPosts],
  );

  return (
    <div className="space-y-14 sm:space-y-16">
      <MarketStoryHero story={story} loading={loading} error={error} onRetry={reload} />

      <LiveEvidenceSection
        briefing={story.briefing}
        posts={story.evidencePosts}
        excludedCount={story.activity?.excludedNonMarketPosts}
      />

      <Panel pad="lg" className="space-y-4">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <div className="max-w-3xl">
            <div className="radar-kicker">Methodology &amp; caveat</div>
            <p className="font-display mt-2 text-lg font-semibold leading-snug text-slate-100">
              {story.divergenceCaveat}
            </p>
            <p className="mt-1.5 text-sm leading-relaxed text-slate-400">
              Three plain-English guides cover the Panic Score math, Fear &amp; Greed overlap, and how to read source evidence without treating a label as a forecast.
            </p>
          </div>
          <div className="flex shrink-0 flex-wrap gap-3">
            <Link to="/learn" className="radar-button-ghost px-4 py-2 text-sm">
              Read the guides →
            </Link>
            <Link to="/sources" className="radar-button-ghost px-4 py-2 text-sm">
              Inspect sources
            </Link>
          </div>
        </div>

        <details className="group border-t border-slate-800/80 pt-3">
          <summary className="radar-link inline-flex cursor-pointer list-none items-center gap-1 rounded text-xs font-medium text-slate-400 transition-colors hover:text-slate-200 [&::-webkit-details-marker]:hidden">
            <span>Data notes &amp; timestamps</span>
            <span aria-hidden="true" className="text-sm font-normal leading-none transition-transform group-open:rotate-45">+</span>
          </summary>
          <div className="mt-3 grid items-start gap-4 md:grid-cols-2">
            <div className="space-y-1.5">
              {story.dataNotes.map((note) => (
                <p key={note} className="flex gap-2 text-xs leading-relaxed text-slate-500">
                  <span aria-hidden="true" className="text-cyan-400">•</span>
                  <span>{note}</span>
                </p>
              ))}
            </div>
            {story.feedTimes.length > 0 && (
              <dl className="grid grid-cols-1 gap-2 self-start text-xs sm:grid-cols-2">
                {story.feedTimes.map((item) => (
                  <div key={item.label} className="rounded-lg border border-slate-800/70 bg-slate-950/40 px-3 py-2">
                    <dt className="text-slate-500">{item.label}</dt>
                    <dd className="radar-tabular mt-0.5 font-medium text-slate-300">{item.formatted}</dd>
                  </div>
                ))}
              </dl>
            )}
          </div>
        </details>
      </Panel>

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
