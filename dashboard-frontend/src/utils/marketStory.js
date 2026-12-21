import {
  formatPoints,
  formatPrice,
  formatSignedPercent,
  formatUtcDateTime,
  hrefFor,
} from './format.js';

const NON_MARKET_REDDIT_SOURCES = new Set([
  'reddit_coinbase',
  'reddit_binance',
  'reddit_cryptoscams',
  'reddit_cryptotax',
  'reddit_bitcoinbeginners',
  'reddit_cryptocurrencymeta',
  'reddit_cryptotechnology',
  'reddit_ledgerwallet',
  'reddit_metamask',
  'reddit_trezor',
  'reddit_trustwallet',
  'reddit_kraken',
  'reddit_kucoin',
  'reddit_gemini',
  'reddit_robinhood',
  'reddit_ethdev',
  'reddit_bitcoinmining',
]);

const NON_MARKET_SUBREDDIT_SUBSTRINGS = [
  'scam',
  'support',
  'help',
  'wallet',
  'tax',
  'beginner',
  'meta',
  'mining',
  'jobs',
];

const clampLabel = (value) => (value ? String(value) : null);

const finiteNumber = (value) =>
  typeof value === 'number' && Number.isFinite(value) ? value : null;

const finitePoints = (value) => {
  const num = finiteNumber(value);
  return num !== null ? Math.max(0, num) : 0;
};

const fearGreedTone = (index) => {
  if (typeof index !== 'number') return 'neutral';
  if (index <= 25) return 'bear';
  if (index >= 75) return 'bull';
  return 'neutral';
};

const panicTone = (score) => {
  if (typeof score !== 'number') return 'neutral';
  if (score >= 60) return 'danger';
  if (score >= 40) return 'warn';
  return 'neutral';
};

const activityStateFor = (ratio) => {
  if (ratio <= 0.65) return { state: 'Quiet', toneKey: 'neutral' };
  if (ratio >= 1.35) return { state: 'Surging', toneKey: 'warn' };
  return { state: 'Normal', toneKey: 'neutral' };
};

export const isMarketRedditSource = (source) => {
  const normalized = String(source || '').trim().toLowerCase();
  if (!normalized.startsWith('reddit_')) return false;
  if (NON_MARKET_REDDIT_SOURCES.has(normalized)) return false;
  const sub = normalized.slice('reddit_'.length);
  return !NON_MARKET_SUBREDDIT_SUBSTRINGS.some((token) => sub.includes(token));
};

const normalizePostUrl = (rawUrl) => {
  if (typeof rawUrl !== 'string') return null;
  const trimmed = rawUrl.trim();
  if (!trimmed) return null;
  if (trimmed.startsWith('/r/')) return `https://www.reddit.com${trimmed}`;
  return hrefFor(trimmed, null);
};

/**
 * Pick the component that added the most points. Ties keep the scoring order so
 * the output is deterministic across renders.
 */
export const topPanicComponent = (panic) => {
  const components = Array.isArray(panic?.components) ? panic.components : [];
  if (components.length === 0) return null;
  return components.reduce((best, item) =>
    (item.points ?? 0) > (best.points ?? 0) ? item : best,
  );
};

export const hasUniformWeights = (sources) => {
  const items = Array.isArray(sources?.sources) ? sources.sources : [];
  const weights = items
    .map((item) => item.weight)
    .filter((value) => typeof value === 'number' && Number.isFinite(value));
  if (weights.length === 0) return false;
  return Math.max(...weights) - Math.min(...weights) < 1e-9;
};

/**
 * Select up to 3 deduplicated, scored market-discussion Reddit posts as
 * inspectable evidence behind the Panic Score.
 */
export function selectEvidencePosts(recentPosts, bearishThreshold = -0.05) {
  const items = Array.isArray(recentPosts?.posts)
    ? recentPosts.posts
    : Array.isArray(recentPosts)
      ? recentPosts
      : [];

  const seenTitles = new Set();
  const eligible = [];
  for (const post of items) {
    if (!post || !isMarketRedditSource(post.source)) continue;
    const score = finiteNumber(post.score);
    const title = String(post.title || '').trim();
    if (score === null || !title) continue;
    const key = title.toLowerCase().replace(/\s+/g, ' ');
    if (seenTitles.has(key)) continue;
    seenTitles.add(key);

    const thr = Math.abs(finiteNumber(bearishThreshold) ?? 0.05);
    const tone = score <= -thr ? 'bear' : score >= thr ? 'bull' : 'neutral';
    eligible.push({
      id: post.id ?? key,
      subreddit: String(post.source).trim().toLowerCase().slice('reddit_'.length),
      title,
      score,
      url: normalizePostUrl(post.url),
      createdAt: post.created_at || null,
      tone,
    });
  }

  if (eligible.length <= 3) {
    return eligible.sort((a, b) => a.score - b.score);
  }

  const mostBearish = [...eligible].sort((a, b) => a.score - b.score).slice(0, 2);
  const pickedIds = new Set(mostBearish.map((item) => item.id));
  const mostBullish = eligible
    .filter((item) => !pickedIds.has(item.id) && item.score > 0)
    .sort((a, b) => b.score - a.score)[0];

  if (mostBullish) {
    return [...mostBearish, mostBullish];
  }

  const fallbackThird = eligible
    .filter((item) => !pickedIds.has(item.id))
    .sort((a, b) => Math.abs(b.score) - Math.abs(a.score))[0];
  return fallbackThird ? [...mostBearish, fallbackThird] : mostBearish;
}

export function buildMarketStory({
  summary,
  panic,
  sources,
  briefing,
  recentPosts,
} = {}) {
  const btc = finiteNumber(summary?.btc_price);
  const change24 = finiteNumber(summary?.btc_change_24h);
  const change7 = finiteNumber(summary?.btc_change_7d);
  const fg = finiteNumber(summary?.fear_greed_index);
  const fgLabel = clampLabel(summary?.fear_greed_label);
  const panicScore = finiteNumber(panic?.panic_score);
  const panicLabel = clampLabel(panic?.sentiment_label);
  const totalPosts = finiteNumber(panic?.total_posts) ?? 0;
  const bearishPosts = finiteNumber(panic?.bearish_posts) ?? 0;
  const panicHasData = panicScore !== null && panicLabel !== 'No Data' && totalPosts > 0;

  const activityRatio = finiteNumber(panic?.activity_ratio);
  const baselineDailyPosts = finiteNumber(panic?.baseline_daily_posts);
  const baselineWindowDays = finiteNumber(panic?.baseline_window_days);
  const sampleConfidence = panic?.sample_confidence || null;
  const regime = panic?.crowd_regime || null;
  const regimeLabel = clampLabel(panic?.crowd_regime_label);
  const excludedNonMarketPosts = finiteNumber(panic?.excluded_non_market_posts) ?? 0;
  const bearishThreshold = finiteNumber(panic?.bearish_threshold);
  const activityPctDiff =
    activityRatio !== null ? Math.round((activityRatio - 1) * 100) : null;

  const price24 = formatSignedPercent(change24);
  const price7 = formatSignedPercent(change7);
  const price = formatPrice(btc);
  const topDriver = topPanicComponent(panic);

  // Driver split (Market Fear vs. Reddit Crowd) from authoritative API components.
  const components = Array.isArray(panic?.components) ? panic.components : [];
  const totalPoints = components.reduce((sum, item) => sum + finitePoints(item?.points), 0);
  const marketPoints = components
    .filter((item) => item?.key === 'market_fear')
    .reduce((sum, item) => sum + finitePoints(item?.points), 0);
  const redditPoints = Math.max(0, totalPoints - marketPoints);
  const driverSplit =
    totalPoints > 0
      ? {
          totalPoints: Number(totalPoints.toFixed(1)),
          marketPoints: Number(marketPoints.toFixed(1)),
          redditPoints: Number(redditPoints.toFixed(1)),
          marketShare: marketPoints / totalPoints,
          redditShare: redditPoints / totalPoints,
        }
      : null;

  let headline = 'Crypto sentiment, with the math in view';
  if (panicHasData) {
    if (regime === 'quiet_fear') {
      headline =
        activityPctDiff !== null && activityPctDiff <= -15
          ? `Extreme market fear, but Reddit has gone quiet (posting down ${Math.abs(activityPctDiff)}%)`
          : 'Extreme market fear meets a quiet Reddit crowd';
    } else if (regime === 'acute_panic') {
      headline =
        activityPctDiff !== null && activityPctDiff >= 20
          ? `Acute crowd panic: Reddit stress surged as posting jumped ${activityPctDiff}%`
          : 'Acute crowd panic: Reddit sentiment broke below its 60-day norm';
    } else if (regime === 'elevated_stress') {
      headline = 'Crowd stress is elevated across market-discussion subreddits';
    } else if (regime === 'divergent_calm') {
      headline = `Market index reads ${fgLabel || 'Extreme Fear'}, while active Reddit chatter stays calm`;
    } else if (regime === 'calm') {
      headline =
        fg !== null && fg >= 75
          ? `Market reads “${fgLabel || 'Extreme Greed'}”, while Reddit stress stays calm`
          : `Reddit crowd reads Calm at ${formatPoints(panicScore)}/100`;
    } else if (fg !== null && fg <= 25) {
      headline = `Market reads “${fgLabel || 'Extreme Fear'}”, while Reddit panic stays Moderate`;
    } else if (fg !== null && fg >= 75) {
      headline = `Market reads “${fgLabel || 'Extreme Greed'}”, while Reddit panic stays Moderate`;
    } else {
      headline = `Moderate crowd stress across ${totalPosts} market Reddit posts`;
    }
  } else if (price24) {
    const magnitude = price24.replace(/^[+-]/, '');
    const direction =
      change24 > 0.1 ? `up ${magnitude}` : change24 < -0.1 ? `down ${magnitude}` : 'little changed';
    headline =
      direction === 'little changed'
        ? 'Bitcoin is little changed over 24 hours'
        : `Bitcoin is ${direction} over 24 hours`;
  }

  let deck = '';
  if (panicHasData) {
    const baselineNote =
      baselineDailyPosts !== null
        ? ` vs a ${baselineWindowDays || 60}d median of ${baselineDailyPosts}/day`
        : '';
    if (regime === 'quiet_fear') {
      deck = `External Fear & Greed sits at ${fg !== null ? `${fg}/100` : 'extreme lows'}, yet market-discussion subreddits logged ${totalPosts} posts in 24h${baselineNote} with ${bearishPosts} scoring bearish — prolonged downtrends often look like disengagement rather than acute capitulation.`;
    } else if (regime === 'acute_panic') {
      const shiftComp = components.find((item) => item?.key === 'relative_shift');
      const shiftText =
        shiftComp && finitePoints(shiftComp.points) > 0
          ? ` (${shiftComp.points.toFixed(1)}/${shiftComp.max_points} pts from shift vs baseline)`
          : '';
      deck = `Both Reddit stress and market fear are firing: ${bearishPosts} of ${totalPosts} market-discussion posts scored bearish${shiftText}.`;
    } else {
      const driverNote =
        topDriver && finitePoints(topDriver.points) > 0
          ? `${topDriver.label} is the largest contributor (${finitePoints(topDriver.points).toFixed(1)}/${topDriver.max_points} pts). `
          : '';
      const sampleNote = `${bearishPosts} of ${totalPosts} market-discussion posts scored bearish in the last 24h${baselineNote}.`;
      deck = `${driverNote}${sampleNote}`;
    }
    if (sampleConfidence === 'thin') {
      deck += ' Small 24h sample (<20 posts) — treat today’s mix with caution.';
    }
  } else if (panic) {
    deck = 'No scored market-discussion Reddit posts are available for the 24-hour Panic Score.';
  } else if (price) {
    const direction = price24 ? `, ${price24} over 24 hours` : '';
    const week = price7 ? ` and ${price7} over seven days` : '';
    deck = `Bitcoin traded at ${price}${direction}${week}. Reddit panic-score data is temporarily unavailable.`;
  }

  const observedSources = (sources?.sources || []).filter((item) => (item.sample_size || 0) > 0).length;
  const trackedSources = (sources?.sources || []).length;
  const uniformWeights = hasUniformWeights(sources);

  const whyPoints = [];
  if (panicHasData || fg !== null) {
    whyPoints.push({
      title: 'Different inputs — and not independent',
      text: 'The Panic Score combines Reddit posts with market context, including Fear & Greed (up to 25 of 100 points). Because one feeds the other, agreement is partly by design, not two separate votes.',
    });
  }
  if (change24 !== null || fg !== null) {
    whyPoints.push({
      title: 'Different windows',
      text: 'Price moves, the 24-hour Reddit score, and the latest Fear & Greed reading can cover different periods. A one-day move does not erase a seven-day trend.',
    });
  }
  whyPoints.push({
    title: 'A reading is not a forecast',
    text: 'These labels describe current conditions. They do not establish what happens next, and source-accuracy labels are historical observations rather than guarantees.',
  });

  const middleSignal =
    activityRatio !== null
      ? (() => {
          const act = activityStateFor(activityRatio);
          return {
            key: 'activity',
            label: 'Crowd Activity',
            value: activityRatio.toFixed(2),
            unit: '× norm',
            state: act.state,
            toneKey: act.toneKey,
            description: `${totalPosts} market posts vs ${baselineDailyPosts ?? '—'}/day ${baselineWindowDays || 60}d median.`,
            to: '/dashboard#breakdown',
          };
        })()
      : {
          key: 'volatility',
          label: '24h volatility',
          value:
            typeof summary?.volatility_24h === 'number'
              ? summary.volatility_24h.toFixed(1)
              : null,
          unit: '%',
          state: summary?.volatility_state || 'Unavailable',
          toneKey: ['High', 'Extreme'].includes(summary?.volatility_state) ? 'warn' : 'neutral',
          description: 'Describes the size of recent price moves, not their direction.',
          to: '/learn/reading-crypto-sentiment',
        };

  const signals = [
    {
      key: 'panic',
      label: 'Panic Score',
      value: panicHasData ? formatPoints(panicScore) : null,
      unit: '/100',
      state: panicHasData ? panicLabel : 'Unavailable',
      toneKey: panicTone(panicHasData ? panicScore : undefined),
      delta24h: finiteNumber(panic?.panic_score_24h_delta),
      description: panicHasData
        ? `${bearishPosts} of ${totalPosts} market posts scored bearish${bearishThreshold !== null ? ` (< ${bearishThreshold.toFixed(2)})` : ''}.`
        : 'No scored Reddit posts in the current 24-hour window.',
      to: '/learn/panic-score',
    },
    middleSignal,
    {
      key: 'fear-greed',
      label: 'Fear & Greed',
      value: fg !== null ? String(fg) : null,
      unit: '/100',
      state: fgLabel || 'Unavailable',
      toneKey: fearGreedTone(fg),
      description: 'External Alternative.me index; contributes up to 25/100 pts to Panic Score.',
      to: '/learn/fear-and-greed',
    },
  ];

  const feedTimes = [
    { label: 'Reddit sentiment', timestamp: summary?.sentiment_as_of },
    { label: 'Fear & Greed / volatility', timestamp: summary?.market_as_of },
    { label: 'BTC price', timestamp: summary?.price_as_of },
    { label: '24h panic window', timestamp: panic?.as_of },
  ]
    .filter((item) => item.timestamp)
    .map((item) => ({ ...item, formatted: formatUtcDateTime(item.timestamp) }))
    .filter((item) => item.formatted);

  const dataNotes = [];
  if (trackedSources > 0) {
    dataNotes.push(
      `${trackedSources} sources are listed in the ranking; ${observedSources} currently have recorded outcome samples.`,
    );
  }
  if (uniformWeights) {
    dataNotes.push(
      'Published source weights are currently tied, so source weighting should be read as provisional while evidence accumulates.',
    );
  }
  if (excludedNonMarketPosts > 0) {
    dataNotes.push(
      `${excludedNonMarketPosts} post${excludedNonMarketPosts === 1 ? '' : 's'} from exchange-support, scam-report, wallet-help, or tax subreddits were excluded from the Panic Score.`,
    );
  }
  dataNotes.push('Snapshot time is the newest of the sentiment, market, and price feeds; they can update at different intervals.');
  dataNotes.push('Readings can be missing or stale; unavailable values are shown as unavailable, not as zero.');

  const leadSignal = Array.isArray(briefing?.signals) ? briefing.signals[0] || null : null;

  return {
    hasCoreData: panicHasData || fg !== null || btc !== null,
    updatedAt: summary?.as_of || panic?.as_of || briefing?.generated_at || null,
    updatedLabel: formatUtcDateTime(summary?.as_of || panic?.as_of || briefing?.generated_at),
    headline,
    deck:
      deck ||
      'Live market data is loading or temporarily unavailable. The methodology pages explain every reading.',
    whyPoints,
    topDriver,
    driverSplit,
    marketStrip: {
      btcPrice: price,
      change24,
      change24Text: price24,
      change7Text: price7,
      volatility24h:
        typeof summary?.volatility_24h === 'number' ? summary.volatility_24h.toFixed(1) : null,
      volatilityState: summary?.volatility_state || null,
    },
    activity: {
      ratio: activityRatio,
      baselineDailyPosts,
      baselineWindowDays,
      currentPosts: totalPosts,
      pctDiff: activityPctDiff,
      sampleConfidence,
      regime,
      regimeLabel,
      excludedNonMarketPosts,
    },
    divergenceCaveat:
      'Fear & Greed contributes up to 25 points to the Panic Score, so the two readings are not independent.',
    signals,
    evidencePosts: selectEvidencePosts(recentPosts, bearishThreshold ?? -0.05),
    feedTimes,
    dataNotes,
    uniformWeights,
    observedSources,
    trackedSources,
    briefing: briefing
      ? {
          date: briefing.date,
          generatedAt: briefing.generated_at,
          lead: leadSignal?.headline || briefing.top_3_hooks?.[0] || null,
          leadSignal: leadSignal
            ? {
                headline: leadSignal.headline,
                source: leadSignal.source || null,
                whyInteresting: leadSignal.why_interesting || null,
                url: hrefFor(leadSignal.url, null),
              }
            : null,
          summary: briefing.summary || null,
          hooks: (briefing.top_3_hooks || []).slice(1, 3),
          signalCount: briefing.signals?.length || 0,
        }
      : null,
  };
}

export default buildMarketStory;
