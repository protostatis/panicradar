import test from 'node:test';
import assert from 'node:assert/strict';
import {
  formatCalendarDate,
  formatPrice,
  formatRatePercent,
  formatSignedPercent,
  formatUtcDateTime,
  hrefFor,
} from './format.js';

test('rate formatting converts API fractions into percentages', () => {
  assert.equal(formatRatePercent(0.077), '7.7%');
  assert.equal(formatRatePercent(0.0004, 2), '0.04%');
  assert.equal(formatRatePercent(null), null);
  assert.equal(formatRatePercent(undefined), null);
});

test('missing values never render as misleading zeroes', () => {
  assert.equal(formatSignedPercent(null), null);
  assert.equal(formatPrice(undefined), null);
  assert.equal(formatUtcDateTime('not-a-date'), null);
  assert.equal(formatCalendarDate(null), null);
});

test('price and signed percentage formatting are compact and stable', () => {
  assert.equal(formatPrice(44848), '$44,848');
  assert.equal(formatPrice(0.7416), '$0.7416');
  assert.equal(formatSignedPercent(1.2), '+1.2%');
  assert.equal(formatSignedPercent(-11.07), '-11.1%');
  assert.equal(formatSignedPercent(0), '0.0%');
});

test('calendar dates are formatted in UTC so the stored day does not shift', () => {
  assert.equal(formatCalendarDate('2026-12-17'), 'Thursday, December 17');
});

test('external links only allow http and https', () => {
  assert.equal(hrefFor('https://example.com/a'), 'https://example.com/a');
  assert.equal(hrefFor('javascript:alert(1)'), '#');
  assert.equal(hrefFor(''), '#');
});
