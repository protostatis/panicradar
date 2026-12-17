import test from 'node:test';
import assert from 'node:assert/strict';
import { buildMarketStory, hasUniformWeights, topPanicComponent } from './marketStory.js';

const summary = {
  as_of: '2026-12-17T02:55:00+00:00',
  sentiment_as_of: '2026-12-17T02:30:00+00:00',
  market_as_of: '2026-12-17T02:51:00+00:00',
  price_as_of: '2026-12-17T02:55:00+00:00',
  btc_price: 44848,
  btc_change_24h: 1.2,
  btc_change_7d: -11.07,
  fear_greed_index: 8,
  fear_greed_label: 'Extreme Fear',
  volatility_24h: 5.387,
  volatility_state: 'High',
};

const panic = {
  panic_score: 32.4,
  total_posts: 47,
  bearish_posts: 7,
  bullish_posts: 2,
  sentiment_label: 'Moderate',
  as_of: '2026-12-17T02:30:00+00:00',
  components: [
    { key: 'bearish_share', label: 'Bearish post share', points: 3.7, max_points: 25, available: true, detail: '7 of 47 posts scored below -0.10' },
    { key: 'market_fear', label: 'Market fear context', points: 23.0, max_points: 25, available: true, detail: 'Fear & Greed at 8/100' },
  ],
};

test('hero explains the actual price-vs-sentiment contrast with exact numbers', () => {
  const story = buildMarketStory({ summary, panic });
  assert.match(story.headline, /up 1\.2%/);
  assert.match(story.headline, /Extreme Fear/);
  assert.match(story.deck, /\$44,848/);
  assert.match(story.deck, /-11\.1%/);
  assert.match(story.deck, /32\.4\/100/);
  assert.match(story.deck, /7 of 47/);
  assert.match(story.deck, /8\/100/);
});

test('explanation states that Fear & Greed is an input, not an independent vote', () => {
  const story = buildMarketStory({ summary, panic });
  assert.match(story.divergenceCaveat, /not independent/);
  assert.match(story.whyPoints[0].text, /up to 25 of 100 points/);
  assert.match(story.whyPoints[0].text, /partly by design/);
});

test('top panic component is deterministic when points tie', () => {
  assert.equal(topPanicComponent(panic).key, 'market_fear');
  assert.equal(topPanicComponent({ components: [] }), null);
});

test('missing feeds produce unavailable values and no NaN or undefined', () => {
  const story = buildMarketStory({ summary: null, panic: null });
  assert.equal(story.hasCoreData, false);
  assert.doesNotMatch(story.headline, /NaN|undefined/);
  assert.equal(story.signals[0].value, null);
  assert.equal(story.signals[0].state, 'Unavailable');
  assert.equal(story.updatedAt, null);
  assert.ok(story.dataNotes.some((note) => note.includes('not as zero')));
});

test('partial data still renders the available reading without inventing the rest', () => {
  const story = buildMarketStory({ summary: null, panic });
  assert.match(story.headline, /Moderate/);
  assert.equal(story.signals[0].value, '32.4');
  assert.equal(story.signals[1].value, null);
  assert.equal(story.signals[2].value, null);
  assert.equal(story.hasCoreData, true);
});

test('input observation timestamps are exposed separately', () => {
  const story = buildMarketStory({ summary, panic });
  assert.deepEqual(
    story.feedTimes.map((item) => item.label),
    ['Reddit sentiment', 'Fear & Greed / volatility', 'BTC price', '24h panic window'],
  );
  assert.ok(story.feedTimes.every((item) => item.formatted.endsWith('UTC')));
});

test('zero change is described as little changed, not as a drop', () => {
  const story = buildMarketStory({
    summary: { ...summary, btc_change_24h: 0 },
    panic,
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
    panic,
    sources: { sources: [{ weight: 0.01, sample_size: 10 }, { weight: 0.01, sample_size: 0 }] },
  });
  assert.equal(story.uniformWeights, true);
  assert.equal(story.trackedSources, 2);
  assert.equal(story.observedSources, 1);
  assert.ok(story.dataNotes.some((note) => note.includes('weights are currently tied')));
});
