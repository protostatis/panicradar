import { formatPoints, formatPrice, formatSignedPercent, formatUtcDateTime } from './format.js';

const FEAR_GREED_FLOOR = 25;
const GREED_CEILING = 75;

const clampLabel = (value) => (value ? String(value) : null);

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

export function buildMarketStory({ summary, panic, sources, briefing } = {}) {
  const btc = summary?.btc_price;
  const change24 = summary?.btc_change_24h;
  const change7 = summary?.btc_change_7d;
  const fg = summary?.fear_greed_index;
  const fgLabel = clampLabel(summary?.fear_greed_label);
  const panicScore = panic?.panic_score;
  const panicLabel = clampLabel(panic?.sentiment_label);
  const panicHasData =
    typeof panicScore === 'number' &&
    panicLabel !== 'No Data' &&
    (panic?.total_posts ?? 0) > 0;

  const price24 = formatSignedPercent(change24);
  const price7 = formatSignedPercent(change7);
  const price = formatPrice(btc);

  let headline = 'Crypto sentiment, with the math in view';
  if (price24 && fgLabel) {
    const magnitude = price24.replace(/^[+-]/, '');
    const direction =
      change24 > 0.1 ? `up ${magnitude}` : change24 < -0.1 ? `down ${magnitude}` : 'little changed';
    if (fg <= FEAR_GREED_FLOOR) {
      headline = `Bitcoin is ${direction} while the market reads “${fgLabel}”`;
    } else if (fg >= GREED_CEILING) {
      headline = `Bitcoin is ${direction} while the market reads “${fgLabel}”`;
    } else if (panicLabel) {
      headline = `Bitcoin is ${direction}. Crowd sentiment reads “${panicLabel}”.`;
    } else {
      headline = `Bitcoin is ${direction} today`;
    }
  } else if (price24) {
    headline = `Bitcoin is ${change24 >= 0 ? 'up' : 'down'} ${price24.replace(/^[+-]/, '')} over 24 hours`;
  } else if (panicHasData) {
    headline = `Today’s crowd read: ${panicLabel} at ${formatPoints(panicScore)}/100`;
  }

  const deckParts = [];
  if (price) {
    const direction = price24 ? `, ${price24} over 24 hours` : '';
    const week = price7 ? ` and ${price7} over seven days` : '';
    deckParts.push(`Bitcoin traded at ${price}${direction}${week}.`);
  }
  if (panicHasData) {
    deckParts.push(
      `The 24-hour Panic Score is ${formatPoints(panicScore)}/100 (${panicLabel}): ${panic.bearish_posts} of ${panic.total_posts} scored Reddit posts crossed the bearish threshold.`,
    );
  } else if (panic) {
    deckParts.push('No scored Reddit posts are available for the 24-hour Panic Score.');
  }
  if (typeof fg === 'number') {
    deckParts.push(
      `The Fear & Greed Index reads ${fg}/100${fgLabel ? ` (“${fgLabel}”)` : ''}.`,
    );
  }

  const topDriver = topPanicComponent(panic);
  const observedSources = (sources?.sources || []).filter((item) => (item.sample_size || 0) > 0).length;
  const trackedSources = (sources?.sources || []).length;
  const uniformWeights = hasUniformWeights(sources);

  const whyPoints = [];
  if (panicHasData || typeof fg === 'number') {
    whyPoints.push({
      title: 'Different inputs — and not independent',
      text: 'The Panic Score combines Reddit posts with market context, including Fear & Greed (up to 25 of 100 points). Because one feeds the other, agreement is partly by design, not two separate votes.',
    });
  }
  if (typeof change24 === 'number' || typeof fg === 'number') {
    whyPoints.push({
      title: 'Different windows',
      text: 'Price moves, the 24-hour Reddit score, and the latest Fear & Greed reading can cover different periods. A one-day move does not erase a seven-day trend.',
    });
  }
  whyPoints.push({
    title: 'A reading is not a forecast',
    text: 'These labels describe current conditions. They do not establish what happens next, and source-accuracy labels are historical observations rather than guarantees.',
  });

  const signals = [
    {
      key: 'panic',
      label: 'Panic Score',
      value: panicHasData ? formatPoints(panicScore) : null,
      unit: '/100',
      state: panicHasData ? panicLabel : 'Unavailable',
      toneKey: panicTone(panicHasData ? panicScore : undefined),
      description: panicHasData
        ? `${panic.bearish_posts} of ${panic.total_posts} Reddit posts scored bearish in the 24h sample.`
        : 'No scored Reddit posts in the current 24-hour window.',
      to: '/learn/panic-score',
    },
    {
      key: 'fear-greed',
      label: 'Fear & Greed',
      value: typeof fg === 'number' ? String(fg) : null,
      unit: '/100',
      state: fgLabel || 'Unavailable',
      toneKey: fearGreedTone(fg),
      description: 'External index from Alternative.me. Also used as one input to the Panic Score.',
      to: '/learn/fear-and-greed',
    },
    {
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
  dataNotes.push('Snapshot time is the newest of the sentiment, market, and price feeds; they can update at different intervals.');
  dataNotes.push('Readings can be missing or stale; unavailable values are shown as unavailable, not as zero.');

  return {
    hasCoreData: panicHasData || typeof fg === 'number' || typeof btc === 'number',
    updatedAt: summary?.as_of || panic?.as_of || briefing?.generated_at || null,
    updatedLabel: formatUtcDateTime(summary?.as_of || panic?.as_of || briefing?.generated_at),
    headline,
    deck: deckParts.join(' ') || 'Live market data is loading or temporarily unavailable. The methodology pages explain every reading.',
    whyPoints,
    topDriver,
    divergenceCaveat:
      'Fear & Greed contributes up to 25 points to the Panic Score, so the two readings are not independent.',
    signals,
    feedTimes,
    dataNotes,
    uniformWeights,
    observedSources,
    trackedSources,
    briefing: briefing
      ? {
          date: briefing.date,
          generatedAt: briefing.generated_at,
          lead: briefing.top_3_hooks?.[0] || briefing.signals?.[0]?.headline || null,
          summary: briefing.summary || null,
          hooks: (briefing.top_3_hooks || []).slice(1, 3),
          signalCount: briefing.signals?.length || 0,
        }
      : null,
  };
}

export default buildMarketStory;
