import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { parseForwardPaper, formatForwardWeight } from './forwardPaper.js';

const base = { status: 'available', summary: { decisions: 1, pending: 0, realized: 0, unavailable: 1 }, decisions: [{ decision_id: 'd1', published_at: '2025-01-01T00:00:00Z', input_cutoff: '2024-12-31T00:00:00Z', window_start: '2025-01-02T00:00:00Z', window_end: '2025-01-03T00:00:00Z', model_version: 'm1', run_id: 'r1', weights: { BTC: 1, ETH: 0, USD: 0 }, benchmark: { BTC: 0, ETH: 0, USD: 1 }, previous_weights: null, cost_bps: 1, cost_rule: 'l1', status: 'unavailable', current_outcome: null, outcomes: [{ event_id: 'e1', recorded_at: '2025-01-04T00:00:00Z', status: 'unavailable', payload: { reason: 'missing' } }, { event_id: 'e2', recorded_at: '2025-01-05T00:00:00Z', status: 'corrected', payload: { reason: 'correction' } }] }] };
describe('forward paper parser', () => {
  it('accepts valid records and preserves correction events', () => { const p = parseForwardPaper(base); assert.equal(p.decisions[0].outcomes.length, 2); assert.equal(formatForwardWeight(.5), '50.0%'); });
  it('accepts empty and unavailable states', () => { for (const status of ['empty','unavailable']) assert.equal(parseForwardPaper({ status, summary: { decisions: 0, pending: 0, realized: 0, unavailable: 0 }, decisions: [] }).status, status); });
  it('rejects malformed and non-finite values', () => { assert.equal(parseForwardPaper({ ...base, decisions: [{ ...base.decisions[0], cost_bps: NaN }] }), null); assert.equal(parseForwardPaper({ ...base, summary: { ...base.summary, pending: 1 } }), null); });
});
