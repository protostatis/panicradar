/**
 * Formatting helpers shared by the live market story, dashboard, and
 * explainer pages. Null/undefined values stay visibly unavailable rather than
 * being coerced to zero.
 */

export const formatSignedPercent = (value, digits = 1) => {
  if (typeof value !== 'number' || !Number.isFinite(value)) return null;
  const sign = value > 0 ? '+' : '';
  return `${sign}${value.toFixed(digits)}%`;
};

export const formatPrice = (value) => {
  if (typeof value !== 'number' || !Number.isFinite(value)) return null;
  if (value >= 1000) {
    return `$${value.toLocaleString('en-US', { maximumFractionDigits: 0 })}`;
  }
  if (value >= 1) return `$${value.toFixed(2)}`;
  return `$${value.toFixed(4)}`;
};

export const formatPoints = (value, digits = 1) => {
  if (typeof value !== 'number' || !Number.isFinite(value)) return null;
  return value.toFixed(digits);
};

/** Convert an API rate stored as a fraction (0.077) to a display percent. */
export const formatRatePercent = (value, digits = 1) => {
  if (typeof value !== 'number' || !Number.isFinite(value)) return null;
  return `${(value * 100).toFixed(digits)}%`;
};

export const formatCalendarDate = (dateStr) => {
  if (!dateStr) return null;
  const isDateOnly = /^\d{4}-\d{2}-\d{2}$/.test(dateStr);
  const date = new Date(isDateOnly ? `${dateStr}T00:00:00Z` : dateStr);
  if (Number.isNaN(date.getTime())) return null;
  return date.toLocaleDateString('en-US', {
    weekday: 'long',
    month: 'long',
    day: 'numeric',
    timeZone: 'UTC',
  });
};

export const formatUtcDateTime = (value) => {
  if (!value) return null;
  const date = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  return `${date.toLocaleString('en-US', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
    timeZone: 'UTC',
  })} UTC`;
};

export const prettySourceName = (source = '') =>
  String(source).replace('reddit_', 'r/').replace('4chan_', '/').replace(/_/g, '');

export const hrefFor = (url, fallback = '#') => {
  if (typeof url === 'string' && /^https?:\/\//i.test(url)) return url;
  return fallback;
};
