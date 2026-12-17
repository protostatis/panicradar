import { useState, useEffect, useMemo, useCallback } from 'react';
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
import { ChartSyncProvider } from '../context/ChartSyncContext';
import SectionHeader from '../components/ui/SectionHeader';
import FreshnessChip from '../components/ui/FreshnessChip';
import ContrarianLens, { lensFromBelief } from '../components/ui/ContrarianLens';
import { prettySourceName } from '../utils/format';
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

const Dashboard = () => {
  useRouteSEO('/dashboard');
  const [summary, setSummary] = useState(null);
  const [affiliates, setAffiliates] = useState(null);
  const [beliefs, setBeliefs] = useState(null);
  const [panicScore, setPanicScore] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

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
    const active = beliefs?.beliefs?.filter((b) => b.total_crawls >= 20) || [];
    const contrarian = active
      .filter((b) => b.type_label === 'Contrarian')
      .sort((a, b) => (a.accuracy ?? 1) - (b.accuracy ?? 1));
    return contrarian[0] || null;
  }, [beliefs]);

  if (loading) return <LoadingSpinner message="Loading dashboard data…" />;
  if (error && !summary && !panicScore) {
    return <ErrorMessage message={error} onRetry={() => loadData()} />;
  }

  return (
    <ChartSyncProvider>
      <div className="space-y-10">
        <header className="radar-reveal">
          <SectionHeader
            as="h1"
            kicker="Live crowd-risk console"
            kickerTick
            title="Crypto market, in context"
            description="Current crowd readings, timestamps, and the inputs behind the headline numbers. The model describes conditions; it does not predict price direction."
            actions={
              <FreshnessChip
                updatedAt={summary?.as_of || panicScore?.as_of}
                staleAfterMs={90 * 60 * 1000}
                label="Snapshot as of"
              />
            }
          />
        </header>

        {/* READ — headline, interpretation, and current-state cards first */}
        <section className="radar-reveal space-y-5" style={{ animationDelay: '60ms' }} aria-labelledby="market-read-heading">
          <div className="grid gap-5 lg:grid-cols-[1.25fr_0.75fr]">
            <div className="radar-panel radar-panel--accent p-6 sm:p-8">
              <div className="radar-kicker radar-kicker--tick">The 60-second read</div>
              <h2 id="market-read-heading" className="font-display mt-3 text-2xl font-semibold leading-snug tracking-tight text-slate-50 sm:text-3xl">
                {story.headline}
              </h2>
              <p className="mt-4 max-w-3xl text-sm leading-relaxed text-slate-300 sm:text-base">
                {story.deck}
              </p>
              <Link to="/learn/reading-crypto-sentiment" className="mt-4 inline-block text-sm font-medium text-cyan-300 hover:text-cyan-200">
                How to read these readings →
              </Link>
            </div>
            <div className="radar-card p-5 sm:p-6">
              <div className="text-xs font-semibold uppercase tracking-[0.2em] text-slate-500">
                Data notes
              </div>
              <p className="mt-3 text-sm font-medium leading-relaxed text-slate-200">
                {story.divergenceCaveat}
              </p>
              {story.feedTimes.length > 0 && (
                <dl className="mt-3 space-y-1.5 border-t border-slate-800 pt-3">
                  {story.feedTimes.map((feed) => (
                    <div key={feed.label} className="flex items-start justify-between gap-3 text-xs">
                      <dt className="text-slate-500">{feed.label}</dt>
                      <dd className="text-right text-slate-400">{feed.formatted}</dd>
                    </div>
                  ))}
                </dl>
              )}
              <div className="mt-4 space-y-2 border-t border-slate-800 pt-3">
                {story.dataNotes.map((note) => (
                  <p key={note} className="flex gap-2 text-xs leading-relaxed text-slate-500">
                    <span aria-hidden="true" className="text-cyan-400">•</span>
                    <span>{note}</span>
                  </p>
                ))}
              </div>
            </div>
          </div>

          <div>
            <h2 className="sr-only">Current state</h2>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <MetricCard
                title="Panic Score"
                value={
                  typeof panicScore?.panic_score === 'number' && panicScore.total_posts > 0
                    ? panicScore.panic_score
                    : 'Unavailable'
                }
                subtitle={
                  typeof panicScore?.panic_score === 'number' && panicScore.total_posts > 0
                    ? panicScore.sentiment_label
                    : 'No current score'
                }
                score={
                  typeof panicScore?.panic_score === 'number' && panicScore.total_posts > 0
                    ? panicScore.panic_score
                    : undefined
                }
                info="24-hour Reddit sample plus market fear context, including Fear & Greed."
                href="/learn/panic-score"
              />
              <MetricCard
                title="Fear & Greed"
                value={summary?.fear_greed_index ?? 'Unavailable'}
                subtitle={summary?.fear_greed_label || 'No current value'}
                type={getFearGreedCardType(summary?.fear_greed_label)}
                info="External index from Alternative.me. It supplies up to 25 points of the Panic Score."
                href="https://alternative.me/crypto/fear-and-greed-index/"
              />
              <MetricCard
                title="Volatility (24h)"
                value={typeof summary?.volatility_24h === 'number' ? `${summary.volatility_24h.toFixed(1)}%` : 'Unavailable'}
                subtitle={summary?.volatility_state || 'No current value'}
                type={getVolatilityCardType(summary?.volatility_state)}
                info="Realized size of recent price moves, not their direction."
                href="https://www.coinglass.com/volatility"
              />
            </div>
          </div>
        </section>

        {/* EXPLAIN THE SCORE */}
        <section className="radar-reveal grid gap-5 lg:grid-cols-[1.35fr_0.65fr]" style={{ animationDelay: '90ms' }}>
          <PanicBreakdown panic={panicScore} showLink />
          <div className="radar-card p-5 sm:p-6">
            <div className="radar-kicker">Reading the breakdown</div>
            <h2 className="font-display mt-2 text-xl font-semibold text-slate-100">
              Where the score gets its points
            </h2>
            <div className="mt-4 space-y-4">
              {story.whyPoints.map((point) => (
                <div key={point.title}>
                  <h3 className="text-sm font-semibold text-slate-200">{point.title}</h3>
                  <p className="mt-1 text-xs leading-relaxed text-slate-500">{point.text}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* DYNAMICS */}
        <section className="radar-reveal space-y-4" style={{ animationDelay: '120ms' }}>
          <SectionHeader
            as="h2"
            kicker="History"
            kickerTick
            title="Crowd and price over time"
            description="Sentiment and price are plotted on separate panels. Hover to compare dates; one moving first does not prove that it caused the other."
          />
          <BullBearChart />
          <CoinPriceCard />
          <MultiCoinStrip />
        </section>

        {/* LIVE POSTS */}
        <section className="radar-reveal space-y-4" style={{ animationDelay: '150ms' }}>
          <SectionHeader
            as="h2"
            kicker="Examples"
            kickerTick
            title="What the sample looks like"
            description="Individual scored posts behind the aggregate. A few vivid posts are not a trend; use the score and sample size for the overview."
          />
          <RecentPostsFeed />
        </section>

        {/* EVIDENCE */}
        <section className="radar-reveal space-y-4" style={{ animationDelay: '180ms' }}>
          <SectionHeader
            as="h2"
            kicker="Evidence"
            kickerTick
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
              footnote={`${lowerAccuracyExample.total_crawls?.toLocaleString() || 0} analyzed posts · observed accuracy ${((lowerAccuracyExample.accuracy ?? 0) * 100).toFixed(1)}%`}
            />
          )}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <CrowdGauges
              explicitFearPhraseRate={summary?.explicit_fear_phrase_rate}
              explicitEuphoriaPhraseRate={summary?.explicit_euphoria_phrase_rate}
              warningScamPhraseRate={summary?.warning_scam_phrase_rate}
            />
            <VolatilityOutlook volatilityState={summary?.volatility_state} sentimentState={summary?.sentiment_state} />
          </div>
        </section>

        {/* RESOURCES */}
        {affiliates && (
          <section className="radar-reveal space-y-3" style={{ animationDelay: '240ms' }}>
            <div className="flex items-center gap-2">
              <span className="radar-kicker">Resources</span>
              <span className="text-xs text-slate-600">— partner links, clearly separated</span>
            </div>
            <AffiliateBox context={affiliates.context} recommendations={affiliates.recommendations} />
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
