import test from 'node:test';
import assert from 'node:assert/strict';
import {
  buildHistoryCsv,
  formatAxisDate,
  formatCompactUsd,
  formatFullUtcDate,
  formatRangeSpan,
  formatSignedScore,
  summarizeHistory,
} from './historyExplorer.js';

const rows = [
  { date: '2026-12-14', sentiment_score: -0.2, btc_price: 90000, sample_count: 10, fear_greed_index: 40 },
  { date: '2026-12-15', sentiment_score: null, btc_price: 95000, sample_count: 0, fear_greed_index: 45 },
  { date: '2026-12-16', sentiment_score: 0.1, btc_price: null, sample_count: 2, fear_greed_index: null },
  { date: '2026-12-17', sentiment_score: 0.3, btc_price: 99000, sample_count: 4, fear_greed_index: 50 },
];

test('summary reports coverage and computes averages only from observations', () => {
  const summary = summarizeHistory(rows);
  assert.equal(summary.totalDays, 4);
  assert.equal(summary.sentimentDays, 3);
  assert.equal(summary.priceDays, 3);
  assert.equal(summary.bothDays, 2);
  assert.ok(Math.abs(summary.avgSentiment - 0.0666666667) < 1e-6);
  assert.equal(summary.priceChangePct, 10);
  assert.equal(summary.firstPriceDate, '2026-12-14');
  assert.equal(summary.lastPriceDate, '2026-12-17');
  assert.equal(summary.hasFearGreed, true);
  assert.deepEqual(summary.sentimentRange, { min: -0.2, max: 0.3 });
  assert.deepEqual(summary.priceRange, { min: 90000, max: 99000 });
});

test('summary handles empty and single-point windows without NaN', () => {
  const empty = summarizeHistory([]);
  assert.equal(empty.totalDays, 0);
  assert.equal(empty.avgSentiment, null);
  assert.equal(empty.priceChangePct, null);
  assert.equal(empty.firstPriceDate, null);
  assert.equal(empty.lastPriceDate, null);
  assert.equal(empty.hasFearGreed, false);
  const one = summarizeHistory([rows[0]]);
  assert.equal(one.priceChangePct, null);
  assert.equal(one.avgSentiment, -0.2);
});

test('price change reports the dates actually compared when endpoints are missing', () => {
  const sparse = [
    { date: '2026-12-10', sentiment_score: null, btc_price: null, fear_greed_index: 20 },
    { date: '2026-12-11', sentiment_score: null, btc_price: null, fear_greed_index: null },
    { date: '2026-12-12', sentiment_score: null, btc_price: 100, fear_greed_index: null },
    { date: '2026-12-13', sentiment_score: null, btc_price: 125, fear_greed_index: null },
    { date: '2026-12-14', sentiment_score: null, btc_price: null, fear_greed_index: null },
  ];
  const summary = summarizeHistory(sparse);
  assert.equal(summary.priceDays, 2);
  assert.equal(summary.firstPriceDate, '2026-12-12');
  assert.equal(summary.lastPriceDate, '2026-12-13');
  assert.equal(summary.priceChangePct, 25);
  assert.equal(summary.hasFearGreed, true);
  assert.equal(summary.sentimentDays, 0);

  const fgOnly = summarizeHistory([sparse[0]]);
  assert.equal(fgOnly.hasFearGreed, true);
  assert.equal(fgOnly.priceChangePct, null);
  assert.equal(fgOnly.firstPriceDate, null);
  assert.equal(fgOnly.lastPriceDate, null);
});

test('formatters keep missing values explicit and range labels scale with window', () => {
  assert.equal(formatSignedScore(0.0342), '+0.034');
  assert.equal(formatSignedScore(-0.2), '-0.200');
  assert.equal(formatSignedScore(null), '—');
  assert.equal(formatCompactUsd(45234.5), '$45k');
  assert.equal(formatCompactUsd(null), '—');
  assert.equal(formatFullUtcDate('2026-12-17'), 'Dec 17, 2026');
  assert.equal(formatRangeSpan('2025-12-18', '2026-12-17'), 'Dec 18, 2025 – Dec 17, 2026 (UTC)');
  assert.equal(formatAxisDate('2026-12-17', 30), 'Dec 17');
  assert.equal(formatAxisDate('2026-12-17', 180), 'Dec 17');
  assert.equal(formatAxisDate('2026-12-17', 365), 'Dec 17');
  assert.equal(formatAxisDate('2026-12-17', 730), "Dec '26");
});

test('CSV export preserves gaps and includes raw plus adjusted sentiment', () => {
  const csvRows = rows.slice(0, 3).map((row) => ({
    ...row,
    adjusted_sentiment_score: row.sentiment_score,
    legacy_sample_count: 0,
    current_sample_count: row.sample_count,
  }));
  const csv = buildHistoryCsv(csvRows);
  const lines = csv.split('\n');
  assert.equal(lines.length, 4);
  assert.equal(
    lines[0],
    'date_utc,sentiment_score_raw,sentiment_score_adjusted,posts_scored,legacy_model_posts,current_model_posts,btc_daily_average_usd,fear_greed_index',
  );
  assert.equal(lines[1], '2026-12-14,-0.2,-0.2,10,0,10,90000,40');
  assert.equal(lines[2], '2026-12-15,,,0,0,0,95000,45');
  assert.equal(lines[3], '2026-12-16,0.1,0.1,2,0,2,,');
});
