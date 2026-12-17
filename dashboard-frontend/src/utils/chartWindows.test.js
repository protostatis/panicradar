import test from 'node:test';
import assert from 'node:assert/strict';
import {
  buildUtcDateRange,
  fillCalendarWindow,
  observedMinMax,
  sumObserved,
  toUtcDateString,
} from './chartWindows.js';

const NOW = new Date('2026-12-17T15:05:00Z');

test('UTC date range is exactly the requested number of calendar days', () => {
  const range = buildUtcDateRange(14, NOW);
  assert.equal(range.length, 14);
  assert.equal(range[0], '2026-12-04');
  assert.equal(range.at(-1), '2026-12-17');
  assert.equal(buildUtcDateRange(30, NOW).length, 30);
});

test('inclusive extra API rows outside the window are ignored', () => {
  const rows = [
    { date: '2026-12-03', bull_count: 99 },
    ...buildUtcDateRange(14, NOW).map((date) => ({ date, bull_count: 1 })),
  ];
  const window = fillCalendarWindow(rows, 14, NOW);
  assert.equal(window.length, 14);
  assert.equal(window[0].date, '2026-12-04');
  assert.equal(sumObserved(window, 'bull_count'), 14);
});

test('missing interior days stay as gaps instead of fabricated zeroes', () => {
  const rows = [
    { date: '2026-12-04', bull_count: 2, bear_count: 1, total_count: 10 },
    // Dec 5 is missing
    { date: '2026-12-06', bull_count: 3, bear_count: 2, total_count: 11 },
  ];
  const window = fillCalendarWindow(rows, 3, new Date('2026-12-06T10:00:00Z'));
  assert.deepEqual(window.map((day) => day.date), ['2026-12-04', '2026-12-05', '2026-12-06']);
  assert.deepEqual(window.map((day) => day.hasData), [true, false, true]);
  assert.equal(window[1].bull_count, undefined);
  assert.equal(sumObserved(window, 'bull_count'), 5);
  assert.equal(window[2].isToday, true);
  assert.equal(window[0].isToday, false);
});

test('today is marked even when it has no observations yet', () => {
  const window = fillCalendarWindow([{ date: '2026-12-16', price: 100 }], 2, NOW);
  assert.equal(window[1].date, '2026-12-17');
  assert.equal(window[1].hasData, false);
  assert.equal(window[1].isToday, true);
});

test('min/max ignore gaps and non-finite values', () => {
  assert.deepEqual(
    observedMinMax([{ price: null }, { price: 100 }, { price: 120 }], 'price'),
    { min: 100, max: 120 },
  );
  assert.deepEqual(
    observedMinMax([{ price: null }, { price: 100 }, { price: 120 }, { price: 80 }], 'price'),
    { min: 80, max: 120 },
  );
  assert.equal(observedMinMax([{ price: null }, { price: NaN }], 'price'), null);
});

test('date and range inputs are validated', () => {
  assert.equal(toUtcDateString('2026-12-17T23:59:59-02:00'), '2026-12-18');
  assert.throws(() => toUtcDateString('not-a-date'), TypeError);
  assert.throws(() => buildUtcDateRange(0, NOW), RangeError);
  assert.equal(fillCalendarWindow(null, 2, NOW).length, 2);
});
