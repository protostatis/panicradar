import test from 'node:test';
import assert from 'node:assert/strict';
import { DIAGNOSTICS_SCHEMA } from './recordedDiagnostics.js';
import { parseWeeklyDiagnostics } from './weeklyDiagnostics.js';

const diagnostics = {
  schema: DIAGNOSTICS_SCHEMA,
  identity: {
    model: 'ppo_macro_wf_early',
    label: 'Macro Allocator',
    decision_date: '2026-12-21',
    cutoff: '2026-12-21T00:00:00+00:00',
    framing: 'weights at this decision apply to the following week',
  },
  provenance: { source: 'weekly-inference', sha256: 'a'.repeat(64) },
  research_status: 'recorded M2 inference snapshot; research paper only, not live advice',
  decision_status: 'recorded M2 snapshot',
  inputs: {
    status: 'recorded',
    cutoff: '2026-12-21T00:00:00+00:00',
    input_audit_status: 'pit-audited',
    input_fingerprint: 'sha256:input',
    input_available_at: '2026-12-21T00:00:00+00:00',
    input_captured_at: '2026-12-21T00:00:00+00:00',
  },
  allocation: { status: 'recorded', assets: { BTC: 0.5, ETH: 0.3, USD: 0.2 } },
  delta_from_prior_frame: { status: 'unavailable', reason: 'prior frame not recorded' },
  seed_disagreement: { status: 'unavailable', reason: 'seed weights not recorded' },
  policy_sensitivity: { status: 'unavailable', reason: 'not recorded' },
  feature_attribution: { status: 'unavailable', reason: 'not recorded' },
  costs: { status: 'recorded', cost_bps: 10, cost_rule: '10bps-per-unit-L1' },
};

const unavailable = {
  status: 'unavailable',
  source: 'weekly_inference',
  research_status: 'paper_only',
  disclaimer: 'Weekly private paper inference only.',
  diagnostics: null,
};

const available = {
  status: 'available',
  source: 'weekly_inference',
  research_status: 'paper_only',
  disclaimer: 'Weekly private paper inference only.',
  run_id: 'run-weekly',
  model_version: 'approved-v1',
  diagnostics,
};

test('weekly diagnostics accept available, stale, and unavailable states', () => {
  assert.equal(parseWeeklyDiagnostics(available).diagnostics.allocation.status, 'recorded');
  assert.equal(
    parseWeeklyDiagnostics({ ...available, status: 'stale', stale_reason: 'latest weekly run failed' })
      .status,
    'stale',
  );
  assert.equal(parseWeeklyDiagnostics(unavailable).diagnostics, null);
});

test('weekly diagnostics reject malformed or unsupported evidence', () => {
  assert.equal(parseWeeklyDiagnostics(null), null);
  assert.equal(parseWeeklyDiagnostics({ ...available, source: 'forward_paper' }), null);
  assert.equal(parseWeeklyDiagnostics({ ...available, diagnostics: null }), null);
  assert.equal(parseWeeklyDiagnostics({ ...available, run_id: '' }), null);
  assert.equal(parseWeeklyDiagnostics({ ...available, status: 'stale' }), null);
  assert.equal(parseWeeklyDiagnostics({ ...unavailable, diagnostics }), null);
  assert.equal(
    parseWeeklyDiagnostics({
      ...available,
      diagnostics: {
        ...diagnostics,
        identity: { ...diagnostics.identity, model: 'adaptive_core' },
      },
    }),
    null,
  );
});
