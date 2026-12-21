import test from 'node:test';
import assert from 'node:assert/strict';
import {
  explainPanicComponent,
  sortPanicComponents,
  summarizePanicBreakdown,
} from './panicBreakdown.js';

const marketLedPanic = {
  panic_score: 26.6,
  total_posts: 25,
  bearish_posts: 0,
  bullish_posts: 3,
  avg_sentiment: 0.014,
  baseline_sentiment: -0.02,
  fear_greed_index: 8,
  sentiment_label: 'Moderate',
  components: [
    {
      key: 'bearish_share',
      label: 'Bearish post share',
      points: 0,
      max_points: 25,
      available: true,
      detail: '0 of 25 posts scored below -0.10',
    },
    {
      key: 'relative_shift',
      label: 'Shift vs 7-day baseline',
      points: 0,
      max_points: 25,
      available: true,
      detail: '24h mean +0.014 vs 7d baseline -0.020',
    },
    {
      key: 'negative_intensity',
      label: 'Negative post intensity',
      points: 2.8,
      max_points: 20,
      available: true,
      detail: 'Average negative-post score -0.042; -0.30 reaches the cap',
    },
    {
      key: 'market_fear',
      label: 'Market fear context',
      points: 23,
      max_points: 25,
      available: true,
      detail: 'Fear & Greed at 8/100; lower readings add more points',
    },
    {
      key: 'fear_language',
      label: 'Explicit fear language',
      points: 0.8,
      max_points: 5,
      available: true,
      detail: '1 of 25 posts contain a literal fear phrase',
    },
  ],
};

test('market-led breakdown leads with the dominant driver and exact numbers', () => {
  const insight = summarizePanicBreakdown(marketLedPanic);

  assert.equal(insight.headline, 'Market fear dominates, but Reddit shows no bearish posts');
  assert.match(insight.summary, /86\.5%/);
  assert.match(insight.summary, /23\.0 of 26\.6 awarded points/);
  assert.match(insight.summary, /None of the 25 sampled Reddit posts/);
  assert.equal(insight.sourceLead, 'market');
  assert.equal(insight.sources[0].isLead, true);
  assert.ok(Math.abs(insight.sources[0].share - 23 / 26.6) < 1e-9);
  assert.ok(Math.abs(insight.sources[1].points - 3.6) < 1e-9);
  assert.equal(insight.sources[1].isLead, false);
});

test('components are sorted by contribution without mutating the API payload', () => {
  const before = marketLedPanic.components.map((component) => component.key);
  const insight = summarizePanicBreakdown(marketLedPanic);

  assert.deepEqual(
    insight.components.map((component) => component.key),
    ['market_fear', 'negative_intensity', 'fear_language', 'bearish_share', 'relative_shift'],
  );
  assert.deepEqual(
    marketLedPanic.components.map((component) => component.key),
    before,
  );
  assert.equal(insight.sharedScale, 25);
  assert.equal(insight.totalPoints, 26.6);
});

test('Reddit sentiment mix derives neutral posts from the three-way counts', () => {
  const insight = summarizePanicBreakdown(marketLedPanic);

  assert.equal(insight.sentiment.total, 25);
  assert.deepEqual(insight.sentiment.bearish, { count: 0, share: 0 });
  assert.equal(insight.sentiment.neutral.count, 22);
  assert.ok(Math.abs(insight.sentiment.neutral.share - 0.88) < 1e-9);
  assert.equal(insight.sentiment.bullish.count, 3);
  assert.ok(Math.abs(insight.sentiment.bullish.share - 0.12) < 1e-9);
});

test('baseline shift reports direction and exact means', () => {
  const insight = summarizePanicBreakdown(marketLedPanic);

  assert.equal(insight.baselineShift.available, true);
  assert.ok(Math.abs(insight.baselineShift.delta - 0.034) < 1e-9);
  assert.equal(insight.baselineShift.average, 0.014);
  assert.equal(insight.baselineShift.baseline, -0.02);

  const fallback = summarizePanicBreakdown({
    ...marketLedPanic,
    baseline_sentiment: null,
  });
  assert.equal(fallback.baselineShift.available, false);
  assert.equal(fallback.baselineShift.delta, null);
});

test('negative intensity explains the threshold gap when no post scores bearish', () => {
  const intensity = marketLedPanic.components.find(
    (component) => component.key === 'negative_intensity',
  );
  assert.equal(
    explainPanicComponent(intensity, marketLedPanic),
    'Some posts were mildly negative, but none crossed the bearish threshold.',
  );
  assert.match(
    explainPanicComponent(intensity, { ...marketLedPanic, bearish_posts: 1 }),
    /Average negative-post score/,
  );
});

test('a Reddit-led score names Reddit inputs and preserves market context', () => {
  const insight = summarizePanicBreakdown({
    total_posts: 40,
    bearish_posts: 18,
    bullish_posts: 4,
    fear_greed_index: 78,
    components: [
      { key: 'bearish_share', points: 20, max_points: 25, available: true, detail: '' },
      { key: 'relative_shift', points: 15, max_points: 25, available: true, detail: '' },
      { key: 'negative_intensity', points: 12, max_points: 20, available: true, detail: '' },
      { key: 'market_fear', points: 5.5, max_points: 25, available: true, detail: '' },
      { key: 'fear_language', points: 4, max_points: 5, available: true, detail: '' },
    ],
  });

  assert.equal(insight.sourceLead, 'reddit');
  assert.equal(insight.headline, 'Reddit sentiment drives today’s score');
  assert.match(insight.summary, /90\.3%/);
  assert.match(insight.summary, /Market fear adds 5\.5 points/);
});

test('missing Fear & Greed is marked unavailable rather than an independent zero', () => {
  const insight = summarizePanicBreakdown({
    total_posts: 10,
    bearish_posts: 4,
    bullish_posts: 1,
    fear_greed_index: null,
    components: [
      { key: 'bearish_share', points: 10, max_points: 25, available: true, detail: '' },
      { key: 'market_fear', points: 0, max_points: 25, available: false, detail: 'Fear & Greed unavailable; 0 of 25 points assigned' },
    ],
  });

  assert.equal(insight.sourceLead, 'reddit');
  assert.equal(insight.sources[0].available, false);
  assert.match(insight.headline, /No market reading/);
  assert.match(insight.summary, /Fear & Greed is unavailable/);
});

test('zero-point components produce no false dominance claim', () => {
  const insight = summarizePanicBreakdown({
    total_posts: 5,
    bearish_posts: 0,
    bullish_posts: 0,
    components: [
      { key: 'bearish_share', points: 0, max_points: 25, available: true },
      { key: 'market_fear', points: 0, max_points: 25, available: false },
    ],
  });

  assert.equal(insight.sourceLead, 'none');
  assert.equal(insight.headline, 'No inputs are adding points today');
  assert.equal(insight.totalPoints, 0);
});

test('component sorting is deterministic on ties and tolerates missing points', () => {
  const sorted = sortPanicComponents([
    { key: 'first', points: 0 },
    { key: 'second', points: 2 },
    { key: 'third' },
    { key: 'fourth', points: 2 },
  ]);

  assert.deepEqual(sorted.map((component) => component.key), [
    'second',
    'fourth',
    'first',
    'third',
  ]);
});

test('breakdown surfaces baseline window, activity ratio, and excluded non-market counts', () => {
  const insight = summarizePanicBreakdown({
    ...marketLedPanic,
    bearish_threshold: -0.05,
    baseline_window_days: 60,
    baseline_daily_posts: 65,
    activity_ratio: 0.38,
    sample_confidence: 'normal',
    crowd_regime: 'quiet_fear',
    crowd_regime_label: 'Quiet Fear (Apathy)',
    excluded_non_market_posts: 4,
  });

  assert.equal(insight.bearishThreshold, -0.05);
  assert.equal(insight.baselineShift.windowDays, 60);
  assert.equal(insight.activity.ratio, 0.38);
  assert.equal(insight.activity.baselineDailyPosts, 65);
  assert.equal(insight.activity.regime, 'quiet_fear');
  assert.equal(insight.activity.excludedNonMarketPosts, 4);
});
