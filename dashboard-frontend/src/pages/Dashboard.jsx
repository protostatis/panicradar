import { useState, useEffect, useMemo, useCallback, useRef } from 'react';
import { Link } from 'react-router-dom';
import MetricCard from '../components/MetricCard';
import BullBearChart from '../components/BullBearChart';
import CoinPriceCard from '../components/CoinPriceCard';
import MultiCoinStrip from '../components/MultiCoinStrip';
import CrowdGauges from '../components/CrowdGauges';
import VolatilityOutlook from '../components/VolatilityOutlook';
import BeliefsSummary from '../components/BeliefsSummary';
import AffiliateBox from '../components/AffiliateBox';
import RecentPostsFeed from '../components/RecentPostsFeed';
import LoadingSpinner from '../components/LoadingSpinner';
import ErrorMessage from '../components/ErrorMessage';
import PanicBreakdown from '../components/PanicBreakdown';
import HistoricalExplorer from '../components/HistoricalExplorer';
import { ChartSyncProvider } from '../context/ChartSyncContext';
import FreshnessChip from '../components/ui/FreshnessChip';
import SectionHeader from '../components/ui/SectionHeader';
import DashboardSectionNav from '../components/ui/DashboardSectionNav';
import ContrarianLens, { lensFromBelief } from '../components/ui/ContrarianLens';
import { trackEvent, GA_EVENTS } from '../utils/analytics';
import { formatUtcDateTime, prettySourceName } from '../utils/format';
import { buildMarketStory } from '../utils/marketStory';
import useRouteSEO from '../hooks/useRouteSEO';
import {
  fetchDashboardSummary,
  fetchAffiliates,
  fetchBayesianBeliefs,
  fetchPanicScore,
} from '../api/client';

const getFearGreedCardType = (label) => {
  if (!label) return 'default';
  if (label.includes('Fear')) return 'fear';
  if (label.includes('Greed')) return 'greed';
  return 'neutral';
};

const getVolatilityCardType = (state) => {
  switch (state) {
    case 'High':
    case 'Extreme':
      return 'high';
    case 'Moderate':
      return 'moderate';
    case 'Low':
      return 'low';
    default:
      return 'default';
  }
};

const formatSignedDecimal = (value, digits = 3) => {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '—';
  return `${value > 0 ? '+' : ''}${value.toFixed(digits)}`;
};

const Dashboard = () => {
  useRouteSEO('/dashboard');
  const [summary, setSummary] = useState(null);
  const [affiliates, setAffiliates] = useState(null);
  const [beliefs, setBeliefs] = useState(null);
  const [panicScore, setPanicScore] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [copiedRead, setCopiedRead] = useState(false);
  const copyTimerRef = useRef(null);

  useEffect(() => () => {
    if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
  }, []);

  const loadData = useCallback(async ({ silent = false } = {}) => {
    if (!silent) setLoading(true);
    setError(null);
    try {
      const results = await Promise.allSettled([
        fetchDashboardSummary(),
        fetchAffiliates(),
        fetchBayesianBeliefs(),
        fetchPanicScore(),
      ]);
      const [summaryResult, affiliateResult, beliefsResult, panicResult] = results;
      const coreFailed = summaryResult.status === 'rejected' && panicResult.status === 'rejected';
      if (coreFailed) {
        setError('Live market data is temporarily unavailable. The guides and methodology remain available.');
        return;
      }
      setSummary(summaryResult.status === 'fulfilled' ? summaryResult.value : null);
      setPanicScore(panicResult.status === 'fulfilled' ? panicResult.value : null);
      setAffiliates(affiliateResult.status === 'fulfilled' ? affiliateResult.value : null);
      setBeliefs(beliefsResult.status === 'fulfilled' ? beliefsResult.value : null);
    } catch {
      setError('Failed to load dashboard data. Please try again.');
    } finally {
      if (!silent) setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
    const interval = setInterval(() => loadData({ silent: true }), 5 * 60 * 1000);
    return () => clearInterval(interval);
  }, [loadData]);

  const story = useMemo(
    () => buildMarketStory({ summary, panic: panicScore }),
    [summary, panicScore],
  );

  const lowerAccuracyExample = useMemo(() => {
    const active = beliefs?.beliefs?.filter((belief) => belief.total_crawls >= 20) || [];
    const contrarian = active
      .filter((belief) => belief.type_label === 'Contrarian')
      .sort((a, b) => (a.accuracy ?? 1) - (b.accuracy ?? 1));
    return contrarian[0] || null;
  }, [beliefs]);

  if (loading) return <LoadingSpinner message="Loading dashboard data…" />;
  if (error && !summary && !panicScore) {
    return <ErrorMessage message={error} onRetry={() => loadData()} />;
  }

  const panicHasData =
    typeof panicScore?.panic_score === 'number' && (panicScore?.total_posts ?? 0) > 0;
  const baselineAvailable =
    typeof panicScore?.baseline_sentiment === 'number' &&
    typeof panicScore?.avg_sentiment === 'number';
  const baselineText = panicScore
    ? baselineAvailable
      ? `${formatSignedDecimal(panicScore.avg_sentiment)} now vs ${formatSignedDecimal(panicScore.baseline_sentiment)} 7d`
      : 'Fallback used · no 7d baseline'
    : '—';
  const fgAsOf = formatUtcDateTime(panicScore?.fear_greed_as_of);

  const handleCopyRead = async () => {
    const scorePart = panicHasData
      ? `${panicScore.panic_score}/100 (${panicScore.sentiment_label})`
      : 'Unavailable';
    const text = `Panic Score: ${scorePart} — ${story.headline}\nhttps://panicradar.ai/dashboard`;
    trackEvent(GA_EVENTS.DASHBOARD_SHARE_CLICK ?? 'dashboard_share_click', {
      location: 'dashboard_mid',
    });

    let ok = false;
    if (navigator.clipboard?.writeText) {
      try {
        await navigator.clipboard.writeText(text);
        ok = true;
      } catch {
        ok = false;
      }
    }
    if (!ok) {
      try {
        const textarea = document.createElement('textarea');
        textarea.value = text;
        textarea.setAttribute('readonly', '');
        textarea.style.position = 'fixed';
        textarea.style.opacity = '0';
        document.body.appendChild(textarea);
        textarea.select();
        ok = document.execCommand('copy');
        textarea.remove();
      } catch {
        ok = false;
      }
    }
    if (ok) {
      setCopiedRead(true);
      if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
      copyTimerRef.current = setTimeout(() => setCopiedRead(false), 2000);
    }
  };

  return (
    <ChartSyncProvider>
      <div className="space-y-8 sm:space-y-10">
        <div id="overview" className="scroll-mt-28 space-y-8 sm:space-y-10">
        <header className="radar-reveal flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
          <div className="max-w-3xl">
            <div className="text-xs font-medium text-slate-400">Live dashboard</div>
            <h1 className="font-display mt-2 text-3xl font-semibold tracking-tight text-slate-50 sm:text-[2.4rem] sm:leading-none">
              Crypto market, in context
            </h1>
            <p className="mt-3 max-w-2xl text-sm leading-relaxed text-slate-400">
              Current crowd readings, timestamps, and the inputs behind the numbers. Descriptive data, not a price-direction forecast.
            </p>
          </div>
          <FreshnessChip
            updatedAt={summary?.as_of || panicScore?.as_of}
            staleAfterMs={90 * 60 * 1000}
            label="Headline updated"
            className="self-start sm:self-auto"
          />
        </header>

        <section className="radar-reveal" aria-label="Current state" style={{ animationDelay: '30ms' }}>
          <div className="grid divide-y divide-slate-800/80 overflow-hidden rounded-2xl border border-slate-800/80 bg-slate-900/20 sm:grid-cols-3 sm:divide-x sm:divide-y-0">
            <MetricCard
              title="Panic Score"
              value={panicHasData ? panicScore.panic_score : 'Unavailable'}
              subtitle={panicHasData ? panicScore.sentiment_label : 'No current score'}
              delta={
                panicHasData && typeof panicScore?.panic_score_24h_delta === 'number'
                  ? `${panicScore.panic_score_24h_delta > 0 ? '+' : panicScore.panic_score_24h_delta < 0 ? '−' : ''}${Math.abs(panicScore.panic_score_24h_delta).toFixed(1)} vs 24h`
                  : null
              }
              score={panicHasData ? panicScore.panic_score : undefined}
              info="24h Reddit sample plus market fear context."
              href="/learn/panic-score"
            />
            <MetricCard
              title="Fear & Greed"
              value={summary?.fear_greed_index ?? 'Unavailable'}
              subtitle={summary?.fear_greed_label || 'No current value'}
              type={getFearGreedCardType(summary?.fear_greed_label)}
              info="External index; also supplies up to 25 Panic Score points."
              href="https://alternative.me/crypto/fear-and-greed-index/"
            />
            <MetricCard
              title="Volatility (24h)"
              value={typeof summary?.volatility_24h === 'number' ? `${summary.volatility_24h.toFixed(1)}%` : 'Unavailable'}
              subtitle={summary?.volatility_state || 'No current value'}
              type={getVolatilityCardType(summary?.volatility_state)}
              info="Realized size of recent price moves, not direction."
              href="https://www.coinglass.com/volatility"
            />
          </div>
        </section>

        <section
          className="radar-reveal grid gap-6 border-y border-slate-800/70 py-6 lg:grid-cols-[2fr_1fr] lg:gap-8"
          style={{ animationDelay: '60ms' }}
          aria-labelledby="market-read-heading"
        >
          <div>
            <div className="text-xs font-medium text-slate-400">Today’s read</div>
            <h2
              id="market-read-heading"
              className="font-display mt-2 max-w-3xl text-2xl font-semibold leading-[1.15] tracking-tight text-slate-50 sm:text-[1.75rem]"
            >
              {story.headline}
            </h2>
            <p className="mt-3 max-w-3xl text-sm leading-6 text-slate-300 sm:text-[15px]">
              {story.deck}
            </p>
            <Link
              to="/learn/reading-crypto-sentiment"
              className="radar-link mt-1 text-sm font-medium text-cyan-300 transition-colors hover:text-cyan-200"
            >
              How to read these readings <span aria-hidden="true">→</span>
            </Link>
          </div>

          <aside className="border-t border-slate-800/70 pt-5 lg:border-l lg:border-t-0 lg:pl-7 lg:pt-0">
            <p className="text-xs font-medium text-slate-400">Observation times</p>
            {story.feedTimes.length > 0 ? (
              <dl className="mt-3 space-y-2">
                {story.feedTimes.map((feed) => (
                  <div key={feed.label} className="flex items-start justify-between gap-4 text-xs">
                    <dt className="text-slate-400">{feed.label}</dt>
                    <dd className="radar-tabular text-right text-slate-300">{feed.formatted}</dd>
                  </div>
                ))}
              </dl>
            ) : (
              <p className="mt-3 text-xs text-slate-400">No observation timestamps available.</p>
            )}

            <details className="group mt-4 border-t border-slate-800/70 pt-3">
              <summary className="radar-link cursor-pointer list-none text-xs font-medium text-slate-400 transition-colors hover:text-slate-300 [&::-webkit-details-marker]:hidden">
                About this snapshot
                <span aria-hidden="true" className="text-sm font-normal leading-none text-slate-400 transition-transform group-open:rotate-45">+</span>
              </summary>
              <div className="mt-2 space-y-2">
                <p className="text-xs leading-relaxed text-slate-400">{story.divergenceCaveat}</p>
                {story.dataNotes.length > 0 && (
                  <ul className="space-y-1.5 pl-3 text-xs leading-relaxed text-slate-400">
                    {story.dataNotes.map((note) => (
                      <li key={note} className="relative before:absolute before:-left-3 before:top-2 before:h-0.5 before:w-1 before:bg-slate-700">{note}</li>
                    ))}
                    <li className="relative before:absolute before:-left-3 before:top-2 before:h-0.5 before:w-1 before:bg-slate-700">
                      History and market panels refresh independently every 5 minutes; the recent-posts feed refreshes every 30 seconds.
                    </li>
                  </ul>
                )}
              </div>
            </details>
          </aside>
        </section>
        </div>

        <DashboardSectionNav
          items={[
            { id: 'overview', label: 'Overview' },
            { id: 'score-breakdown', label: 'Score Breakdown' },
            { id: 'history', label: 'History' },
            { id: 'live-feed', label: 'Live Feed' },
            { id: 'source-evidence', label: 'Sources' },
          ]}
        />

        <section id="score-breakdown" className="radar-reveal scroll-mt-28 space-y-4" style={{ animationDelay: '120ms' }}>
          <PanicBreakdown panic={panicScore} showLink={false} />

          <details className="group border-t border-slate-800/60 pt-3">
            <summary className="radar-link cursor-pointer list-none text-sm font-medium text-slate-300 transition-colors hover:text-slate-100 [&::-webkit-details-marker]:hidden">
              Reading the score: inputs, not independent votes
              <span aria-hidden="true" className="text-base font-normal leading-none text-slate-400 transition-transform group-open:rotate-45">+</span>
            </summary>
            <div className="mt-3 radar-panel p-5 sm:p-6">
              <p className="max-w-3xl text-sm leading-relaxed text-slate-400">
                Fear &amp; Greed can contribute up to 25 of the 100 points. Because it is already inside the Panic Score, agreement between the two is partly by design.
              </p>
              <dl className="mt-4 divide-y divide-slate-800/70 border-y border-slate-800/70 text-sm">
                <div className="flex items-baseline justify-between gap-4 py-2.5">
                  <dt className="text-slate-400">Largest input</dt>
                  <dd className="text-right text-slate-200">
                    {story.topDriver
                      ? `${story.topDriver.label} · ${story.topDriver.points}/${story.topDriver.max_points}`
                      : '—'}
                  </dd>
                </div>
                <div className="flex items-baseline justify-between gap-4 py-2.5">
                  <dt className="text-slate-400">24h sample</dt>
                  <dd className="text-right text-slate-200">
                    {panicHasData ? `${panicScore.total_posts} collected posts · ${panicScore.bearish_posts} bearish` : '—'}
                  </dd>
                </div>
                <div className="flex items-baseline justify-between gap-4 py-2.5">
                  <dt className="text-slate-400">Mean vs baseline</dt>
                  <dd className="radar-tabular text-right text-xs text-slate-300">{baselineText}</dd>
                </div>
                <div className="flex items-baseline justify-between gap-4 py-2.5">
                  <dt className="text-slate-400">F&amp;G observed</dt>
                  <dd className="radar-tabular text-right text-xs text-slate-300">
                    {panicHasData && panicScore.fear_greed_index !== null
                      ? `${panicScore.fear_greed_index}/100${fgAsOf ? ` · ${fgAsOf}` : ''}`
                      : '—'}
                  </dd>
                </div>
              </dl>
              <Link
                to="/learn/panic-score"
                className="radar-link mt-2 text-sm font-medium text-cyan-300 transition-colors hover:text-cyan-200"
              >
                Panic Score methodology <span aria-hidden="true">→</span>
              </Link>
            </div>
          </details>
        </section>

        <section
          aria-label="Follow and share"
          className="radar-reveal flex flex-col gap-4 rounded-2xl border border-slate-800/80 bg-slate-900/35 p-4 sm:flex-row sm:items-center sm:justify-between sm:p-5"
          style={{ animationDelay: '135ms' }}
        >
          <p className="max-w-xl text-sm leading-relaxed text-slate-300">
            Daily briefings, extreme-sentiment alerts, and High Panic (≥60) regime crossings on Telegram, plus a weekly research summary by email.
          </p>
          <div className="flex flex-wrap items-center gap-2.5 shrink-0">
            <a
              href="https://t.me/PanicRadarAlerts"
              target="_blank"
              rel="noopener noreferrer"
              onClick={() => trackEvent(GA_EVENTS.TELEGRAM_CLICK, { location: 'dashboard_mid' })}
              className="radar-button-primary px-4 py-2 text-xs active:scale-[0.97]"
            >
              Telegram Alerts
            </a>
            <a
              href="https://panicradar.substack.com"
              target="_blank"
              rel="noopener noreferrer"
              onClick={() => trackEvent(GA_EVENTS.NEWSLETTER_CLICK, { location: 'dashboard_mid' })}
              className="radar-button-ghost px-4 py-2 text-xs active:scale-[0.97]"
            >
              Weekly Email
            </a>
            <button
              type="button"
              onClick={handleCopyRead}
              className="radar-button-ghost px-4 py-2 text-xs active:scale-[0.97]"
            >
              {copiedRead ? 'Copied \u2713' : "Copy today's read"}
            </button>
          </div>
        </section>

        <section id="history" className="radar-reveal scroll-mt-28 space-y-5 border-t border-slate-800/60 pt-8" style={{ animationDelay: '150ms' }}>
          <SectionHeader
            variant="editorial"
            kicker="History"
            title="Crowd and price over time"
            description="Explore up to two years of daily sentiment and BTC price, then use the shorter windows below for phrase triggers, recent price history, and tracked coins. Shared dates do not prove causation."
          />
          <HistoricalExplorer />
          <div id="history-triggers" className="scroll-mt-28"><BullBearChart /></div>
          <div id="history-price" className="scroll-mt-28"><CoinPriceCard /></div>
          <div id="history-markets" className="scroll-mt-28"><MultiCoinStrip /></div>
        </section>

        <section id="live-feed" className="radar-reveal scroll-mt-28 space-y-5 border-t border-slate-800/60 pt-8" style={{ animationDelay: '180ms' }}>
          <SectionHeader
            variant="editorial"
            kicker="Recent posts"
            title="Recent posts, scored where available"
            description="A live collection feed separate from the 24-hour Panic Score sample. Scores appear as processing completes; a few vivid posts are not a trend."
          />
          <RecentPostsFeed />
        </section>

        <section id="source-evidence" className="radar-reveal scroll-mt-28 space-y-5 border-t border-slate-800/60 pt-8" style={{ animationDelay: '210ms' }}>
          <SectionHeader
            variant="editorial"
            kicker="Source evidence"
            title="What the model has observed"
            description="Historical source accuracy, literal phrase triggers, and realized volatility. Read the sample counts and caveats with each panel."
          />

          {beliefs && <BeliefsSummary beliefs={beliefs.beliefs} lastUpdate={beliefs.last_belief_update} />}

          {lowerAccuracyExample && (
            <ContrarianLens
              source={prettySourceName(lowerAccuracyExample.source)}
              stages={lensFromBelief(
                lowerAccuracyExample,
                lowerAccuracyExample.correlation >= 0 ? 'Positive alignment' : 'Negative alignment',
              )}
              horizon="Observed 4h price window"
              footnote={`${lowerAccuracyExample.total_crawls?.toLocaleString() || 0} collected posts · observed accuracy ${((lowerAccuracyExample.accuracy ?? 0) * 100).toFixed(1)}%`}
            />
          )}

          <div className="radar-panel grid gap-6 p-5 sm:p-6 md:grid-cols-2 md:gap-0">
            <div className="md:pr-7">
              <CrowdGauges
                explicitFearPhraseRate={summary?.explicit_fear_phrase_rate}
                explicitEuphoriaPhraseRate={summary?.explicit_euphoria_phrase_rate}
                warningScamPhraseRate={summary?.warning_scam_phrase_rate}
              />
            </div>
            <div className="border-t border-slate-800/70 pt-6 md:border-l md:border-t-0 md:pl-7 md:pt-0">
              <VolatilityOutlook volatilityState={summary?.volatility_state} sentimentState={summary?.sentiment_state} />
            </div>
          </div>
        </section>

        {affiliates && (
          <section className="radar-reveal border-t border-slate-800/60 pt-6" style={{ animationDelay: '240ms' }}>
            <div className="flex flex-col gap-1 sm:flex-row sm:items-baseline sm:justify-between">
              <h2 className="text-sm font-medium text-slate-300">
                {affiliates.context === 'high_volatility' ? 'Tools for an active market' : 'Partner resources'}
              </h2>
              <p className="text-xs text-slate-400">
                Partner links are clearly separated and do not affect scores or rankings.
              </p>
            </div>
            <div className="mt-4">
              <AffiliateBox context={affiliates.context} recommendations={affiliates.recommendations} />
            </div>
          </section>
        )}

        {error && (
          <p className="rounded-xl border border-amber-400/30 bg-amber-400/[0.06] p-4 text-sm text-amber-200" role="status">
            {error}
          </p>
        )}
      </div>
    </ChartSyncProvider>
  );
};

export default Dashboard;
