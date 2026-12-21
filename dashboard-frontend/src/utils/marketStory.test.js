import test from 'node:test';
import assert from 'node:assert/strict';
import {
  buildMarketStory,
  hasUniformWeights,
  selectEvidencePosts,
  topPanicComponent,
} from './marketStory.js';

const summary = {
  as_of: '2026-12-21T16:00:00+00:00',
  sentiment_as_of: '2026-12-21T15:30:00+00:00',
  market_as_of: '2026-12-21T15:51:00+00:00',
  price_as_of: '2026-12-21T16:00:00+00:00',
  btc_price: 45126,
  btc_change_24h: -2.7,
  btc_change_7d: -3.8,
  fear_greed_index: 14,
  fear_greed_label: 'Extreme Fear',
  volatility_24h: 4.2,
  volatility_state: 'Moderate',
};

const panicQuietFear = {
  panic_score: 36.2,
  total_posts: 18,
  bearish_posts: 4,
  bullish_posts: 2,
  sentiment_label: 'Moderate',
  bearish_threshold: -0.05,
  baseline_window_days: 60,
  baseline_daily_posts: 65,
  activity_ratio: 0.28,
  sample_confidence: 'thin',
  crowd_regime: 'quiet_fear',
  crowd_regime_label: 'Quiet Fear (Apathy)',
  excluded_non_market_posts: 4,
  panic_score_24h_delta: -2.4,
  as_of: '2026-12-21T15:30:00+00:00',
  components: [
    { key: 'bearish_share', label: 'Bearish post share', points: 5.6, max_points: 25, available: true, detail: '4 of 18 market posts scored below -0.05' },
    { key: 'relative_shift', label: 'Shift vs 60-day baseline', points: 2.1, max_points: 25, available: true, detail: '24h mean -0.015 vs 60d mean -0.013' },
    { key: 'negative_intensity', label: 'Negative post intensity', points: 5.5, max_points: 20, available: true, detail: 'Average negative-post score -0.072' },
    { key: 'market_fear', label: 'Market fear context', points: 21.5, max_points: 25, available: true, detail: 'Fear & Greed at 14/100' },
    { key: 'fear_language', label: 'Explicit fear language', points: 1.5, max_points: 5, available: true, detail: '1 of 18 market posts' },
  ],
};

test('quiet_fear regime leads with apathy insight instead of generic ticker copy', () => {
  const story = buildMarketStory({ summary, panic: panicQuietFear });
  assert.match(story.headline, /Reddit has gone quiet/i);
  assert.match(story.headline, /72%/);
  assert.match(story.deck, /14\/100/);
  assert.match(story.deck, /18 posts in 24h/);
  assert.match(story.deck, /Small 24h sample/);
  assert.equal(story.activity.regime, 'quiet_fear');
  assert.equal(story.signals[1].key, 'activity');
  assert.equal(story.signals[1].label, 'Crowd Activity');
  assert.equal(story.signals[1].value, '0.28');
  assert.equal(story.signals[1].state, 'Quiet');
  assert.equal(story.signals[0].delta24h, -2.4);
  assert.equal(story.marketStrip.btcPrice, '$45,126');
  assert.equal(story.marketStrip.change24Text, '-2.7%');
  assert.ok(story.dataNotes.some((n) => n.includes('4 posts from exchange-support')));
});

test('acute_panic, divergent_calm, and calm regimes produce distinct honest headlines', () => {
  const acute = buildMarketStory({
    summary,
    panic: { ...panicQuietFear, panic_score: 68.4, crowd_regime: 'acute_panic', activity_ratio: 1.45, sentiment_label: 'High Panic' },
  });
  assert.match(acute.headline, /Acute crowd panic.*45%/i);

  const divergent = buildMarketStory({
    summary,
    panic: { ...panicQuietFear, panic_score: 28.0, crowd_regime: 'divergent_calm', activity_ratio: 0.95, sentiment_label: 'Moderate' },
  });
  assert.match(divergent.headline, /Extreme Fear.*calm/i);

  const calm = buildMarketStory({
    summary: { ...summary, fear_greed_index: 52, fear_greed_label: 'Neutral' },
    panic: { ...panicQuietFear, panic_score: 14.2, crowd_regime: 'calm', activity_ratio: 1.0, sentiment_label: 'Calm' },
  });
  assert.match(calm.headline, /Calm at 14\.2\/100/);
});

test('driverSplit accurately partitions Market Fear vs Reddit Crowd points', () => {
  const story = buildMarketStory({ summary, panic: panicQuietFear });
  assert.ok(story.driverSplit);
  assert.equal(story.driverSplit.marketPoints, 21.5);
  assert.equal(story.driverSplit.redditPoints, 14.7);
  assert.equal(story.driverSplit.totalPoints, 36.2);
  assert.ok(Math.abs(story.driverSplit.marketShare + story.driverSplit.redditShare - 1) < 1e-9);
});

test('evidencePosts excludes support/scam subs, deduplicates, and picks bearish + bullish', () => {
  const posts = {
    posts: [
      { id: 1, source: 'reddit_coinbase', title: 'Locked out of account', score: -0.24, url: '/r/coinbase/1' },
      { id: 2, source: 'reddit_cryptoscams', title: 'Lost funds to phishing', score: -0.22, url: '/r/cryptoscams/2' },
      { id: 3, source: 'reddit_bitcoin', title: 'Why 2026 drop felt worse', score: -0.11, url: '/r/bitcoin/3' },
      { id: 4, source: 'reddit_bitcoin', title: 'Why 2026 drop felt worse', score: -0.09, url: '/r/bitcoin/4' },
      { id: 5, source: 'reddit_cryptomarkets', title: 'Quantum scare rabbit hole', score: -0.08, url: 'https://reddit.com/r/cryptomarkets/5' },
      { id: 6, source: 'reddit_ethereum', title: 'Dev activity holding steady', score: 0.09, url: 'javascript:alert(1)' },
      { id: 7, source: 'reddit_solana', title: 'Unscored post', score: null, url: '/r/solana/7' },
    ],
  };

  const selected = selectEvidencePosts(posts, -0.05);
  assert.equal(selected.length, 3);
  assert.deepEqual(selected.map((p) => p.id), [3, 5, 6]);
  assert.equal(selected[0].url, 'https://www.reddit.com/r/bitcoin/3');
  assert.equal(selected[2].url, null);
  assert.equal(selected[0].tone, 'bear');
  assert.equal(selected[2].tone, 'bull');
});

test('explanation states that Fear & Greed is an input, not an independent vote', () => {
  const story = buildMarketStory({ summary, panic: panicQuietFear });
  assert.match(story.divergenceCaveat, /not independent/);
  assert.match(story.whyPoints[0].text, /up to 25 of 100 points/);
  assert.match(story.whyPoints[0].text, /partly by design/);
});

test('top panic component is deterministic when points tie', () => {
  assert.equal(topPanicComponent(panicQuietFear).key, 'market_fear');
  assert.equal(topPanicComponent({ components: [] }), null);
});

test('missing feeds produce unavailable values and no NaN or undefined', () => {
  const story = buildMarketStory({ summary: null, panic: null });
  assert.equal(story.hasCoreData, false);
  assert.doesNotMatch(story.headline, /NaN|undefined/);
  assert.equal(story.signals[0].value, null);
  assert.equal(story.signals[0].state, 'Unavailable');
  assert.equal(story.updatedAt, null);
  assert.equal(story.driverSplit, null);
  assert.ok(story.dataNotes.some((note) => note.includes('not as zero')));
});

test('partial data falls back cleanly to volatility card when activity_ratio is missing', () => {
  const story = buildMarketStory({
    summary: null,
    panic: {
      panic_score: 32.4,
      total_posts: 47,
      bearish_posts: 7,
      bullish_posts: 2,
      sentiment_label: 'Moderate',
      components: [],
    },
  });
  assert.match(story.headline, /Moderate crowd stress/);
  assert.equal(story.signals[0].value, '32.4');
  assert.equal(story.signals[1].key, 'volatility');
  assert.equal(story.signals[1].value, null);
  assert.equal(story.signals[2].value, null);
  assert.equal(story.hasCoreData, true);
});

test('input observation timestamps are exposed separately', () => {
  const story = buildMarketStory({ summary, panic: panicQuietFear });
  assert.deepEqual(
    story.feedTimes.map((item) => item.label),
    ['Reddit sentiment', 'Fear & Greed / volatility', 'BTC price', '24h panic window'],
  );
  assert.ok(story.feedTimes.every((item) => item.formatted.endsWith('UTC')));
});

test('zero change without panic data is described as little changed, not as a drop', () => {
  const story = buildMarketStory({
    summary: { ...summary, btc_change_24h: 0 },
    panic: null,
  });
  assert.match(story.headline, /little changed/);
  assert.doesNotMatch(story.headline, /up 0\.0%|down 0\.0%/);
});

test('empty panic payload is unavailable, not a zero score', () => {
  const story = buildMarketStory({
    summary: null,
    panic: {
      panic_score: 0,
      total_posts: 0,
      bearish_posts: 0,
      bullish_posts: 0,
      sentiment_label: 'No Data',
      components: [],
    },
  });
  assert.equal(story.hasCoreData, false);
  assert.equal(story.signals[0].value, null);
  assert.equal(story.signals[0].state, 'Unavailable');
  assert.doesNotMatch(story.deck, /0\.0\/100/);
});

test('uniform source weights are detected and disclosed', () => {
  assert.equal(hasUniformWeights({ sources: [{ weight: 0.01 }, { weight: 0.01 }] }), true);
  assert.equal(hasUniformWeights({ sources: [{ weight: 0.01 }, { weight: 0.2 }] }), false);
  const story = buildMarketStory({
    summary,
    panic: panicQuietFear,
    sources: { sources: [{ weight: 0.01, sample_size: 10 }, { weight: 0.01, sample_size: 0 }] },
  });
  assert.equal(story.uniformWeights, true);
  assert.equal(story.trackedSources, 2);
  assert.equal(story.observedSources, 1);
  assert.ok(story.dataNotes.some((note) => note.includes('weights are currently tied')));
});
