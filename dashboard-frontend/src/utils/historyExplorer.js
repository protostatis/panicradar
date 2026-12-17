export const HISTORY_RANGES = [
  { days: 30, label: '30D', title: '30 days' },
  { days: 90, label: '90D', title: '90 days' },
  { days: 180, label: '6M', title: '6 months' },
  { days: 365, label: '1Y', title: '1 year' },
  { days: 730, label: '2Y', title: '2 years' },
];

export const DEFAULT_HISTORY_DAYS = 365;

const isFiniteNumber = (value) => typeof value === 'number' && Number.isFinite(value);

const parseUtcDate = (dateStr) => {
  const [year, month, day] = String(dateStr).split('-').map(Number);
  const date = new Date(Date.UTC(year, month - 1, day));
  return Number.isNaN(date.getTime()) ? null : date;
};

export const summarizeHistory = (rows = []) => {
  const list = Array.isArray(rows) ? rows : [];
  const sentimentValues = [];
  const priceValues = [];
  let bothDays = 0;

  for (const row of list) {
    const hasSentiment = isFiniteNumber(row?.sentiment_score);
    const hasPrice = isFiniteNumber(row?.btc_price);
    if (hasSentiment) sentimentValues.push(row.sentiment_score);
    if (hasPrice) priceValues.push(row.btc_price);
    if (hasSentiment && hasPrice) bothDays += 1;
  }

  const avgSentiment = sentimentValues.length
    ? sentimentValues.reduce((sum, value) => sum + value, 0) / sentimentValues.length
    : null;
  const priceRows = list.filter((row) => isFiniteNumber(row?.btc_price));
  const firstPrice = priceRows[0]?.btc_price;
  const lastPrice = priceRows[priceRows.length - 1]?.btc_price;
  const priceChangePct =
    priceRows.length >= 2 && firstPrice !== 0
      ? ((lastPrice - firstPrice) / firstPrice) * 100
      : null;

  return {
    totalDays: list.length,
    sentimentDays: sentimentValues.length,
    priceDays: priceValues.length,
    bothDays,
    avgSentiment,
    priceChangePct,
    firstPriceDate: priceRows[0]?.date ?? null,
    lastPriceDate: priceRows[priceRows.length - 1]?.date ?? null,
    hasFearGreed: list.some((row) => isFiniteNumber(row?.fear_greed_index)),
    sentimentRange: sentimentValues.length
      ? { min: Math.min(...sentimentValues), max: Math.max(...sentimentValues) }
      : null,
    priceRange: priceValues.length
      ? { min: Math.min(...priceValues), max: Math.max(...priceValues) }
      : null,
  };
};

export const formatSignedScore = (value, digits = 3) => {
  if (!isFiniteNumber(value)) return '—';
  return `${value > 0 ? '+' : ''}${value.toFixed(digits)}`;
};

export const formatCompactUsd = (value) => {
  if (!isFiniteNumber(value)) return '—';
  if (Math.abs(value) >= 1000) return `$${Math.round(value / 1000).toLocaleString()}k`;
  if (Math.abs(value) >= 1) return `$${value.toFixed(2)}`;
  return `$${value.toFixed(4)}`;
};

export const formatFullUtcDate = (dateStr) => {
  const date = parseUtcDate(dateStr);
  if (!date) return '—';
  return date.toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    timeZone: 'UTC',
  });
};

export const formatRangeSpan = (startDate, endDate) => {
  if (!startDate || !endDate) return null;
  return `${formatFullUtcDate(startDate)} – ${formatFullUtcDate(endDate)} (UTC)`;
};

export const formatAxisDate = (dateStr, rangeDays = 365) => {
  const date = parseUtcDate(dateStr);
  if (!date) return '';
  if (rangeDays <= 365) {
    return date.toLocaleDateString('en-US', {
      month: 'short',
      day: 'numeric',
      timeZone: 'UTC',
    });
  }
  const month = date.toLocaleDateString('en-US', { month: 'short', timeZone: 'UTC' });
  return `${month} '${String(date.getUTCFullYear()).slice(-2)}`;
};

export const buildHistoryCsv = (rows = []) => {
  const header =
    'date_utc,sentiment_score_raw,sentiment_score_adjusted,posts_scored,legacy_model_posts,current_model_posts,btc_daily_average_usd,fear_greed_index';
  const lines = (Array.isArray(rows) ? rows : []).map((row) =>
    [
      row?.date ?? '',
      isFiniteNumber(row?.sentiment_score) ? row.sentiment_score : '',
      isFiniteNumber(row?.adjusted_sentiment_score) ? row.adjusted_sentiment_score : '',
      isFiniteNumber(row?.sample_count) ? row.sample_count : '',
      isFiniteNumber(row?.legacy_sample_count) ? row.legacy_sample_count : '',
      isFiniteNumber(row?.current_sample_count) ? row.current_sample_count : '',
      isFiniteNumber(row?.btc_price) ? row.btc_price : '',
      isFiniteNumber(row?.fear_greed_index) ? row.fear_greed_index : '',
    ].join(','),
  );
  return [header, ...lines].join('\n');
};
