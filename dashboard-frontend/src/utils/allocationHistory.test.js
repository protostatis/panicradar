import test from 'node:test';
import assert from 'node:assert/strict';
import {
  ALLOCATION_HISTORY_TICKS,
  formatAllocationHistoryTick,
} from './allocationHistory.js';

test('allocation history uses stable quarter-weight percentage ticks', () => {
  assert.deepEqual(ALLOCATION_HISTORY_TICKS, [0, 25, 50, 75, 100]);
  assert.deepEqual(
    ALLOCATION_HISTORY_TICKS.map(formatAllocationHistoryTick),
    ['0%', '25%', '50%', '75%', '100%'],
  );
});

test('allocation history rounds floating-point tick values before formatting', () => {
  assert.equal(formatAllocationHistoryTick(100.00000000000003), '100%');
  assert.equal(formatAllocationHistoryTick(24.999999999999996), '25%');
});
