const DAY_MS = 24 * 60 * 60 * 1000;

const utcDateString = (date) => date.toISOString().slice(0, 10);

/**
 * Return the UTC date (YYYY-MM-DD) for a Date/ISO value.
 * Throws for invalid values so callers don't silently chart the wrong day.
 */
export const toUtcDateString = (value = new Date()) => {
  const date = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(date.getTime())) throw new TypeError('Invalid date');
  return utcDateString(date);
};

/** Build an ordered list of the latest `days` UTC calendar dates ending today. */
export const buildUtcDateRange = (days, now = new Date()) => {
  if (!Number.isInteger(days) || days < 1) throw new RangeError('days must be a positive integer');
  const today = toUtcDateString(now);
  const end = Date.parse(`${today}T00:00:00Z`);
  return Array.from({ length: days }, (_, index) =>
    utcDateString(new Date(end - (days - 1 - index) * DAY_MS)),
  );
};

/**
 * Align sparse daily API rows to an explicit UTC calendar window. Missing dates
 * remain present with `hasData: false` instead of being dropped or filled with
 * fabricated zeros. `isToday` marks the current (usually partial) UTC day.
 */
export const fillCalendarWindow = (rows, days, now = new Date()) => {
  const today = toUtcDateString(now);
  const byDate = new Map();
  for (const row of Array.isArray(rows) ? rows : []) {
    if (!row || typeof row.date !== 'string') continue;
    const date = row.date.slice(0, 10);
    if (!byDate.has(date)) byDate.set(date, row);
  }
  return buildUtcDateRange(days, now).map((date) => {
    const row = byDate.get(date);
    if (!row) return { date, hasData: false, isToday: date === today };
    return { ...row, date, hasData: true, isToday: date === today };
  });
};

export const sumObserved = (items, key) =>
  (Array.isArray(items) ? items : []).reduce((total, item) => {
    const value = item?.[key];
    return typeof value === 'number' && Number.isFinite(value) ? total + value : total;
  }, 0);

export const observedMinMax = (items, key) => {
  const values = (Array.isArray(items) ? items : [])
    .map((item) => item?.[key])
    .filter((value) => typeof value === 'number' && Number.isFinite(value));
  if (values.length === 0) return null;
  return { min: Math.min(...values), max: Math.max(...values) };
};
