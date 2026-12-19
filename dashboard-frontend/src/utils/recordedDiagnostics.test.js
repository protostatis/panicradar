import test from 'node:test';
import assert from 'node:assert/strict';
import {
  diagnosticStatusLabel,
  diagnosticsForModel,
  resolveRecordedDiagnostics,
  DIAGNOSTIC_MODELS,
  DIAGNOSTICS_BUNDLE_SCHEMA,
  DIAGNOSTICS_SCHEMA,
  parseDiagnosticsBundle,
  formatDiagnosticDelta,
  formatDiagnosticWeight,
  parseRecordedDiagnostics,
} from './recordedDiagnostics.js';

const recorded = (assets) => ({ status: 'recorded', assets });
const unavailable = (reason = 'not recorded') => ({ status: 'unavailable', reason });

const fixture = {
  schema: DIAGNOSTICS_SCHEMA,
  identity: {
    model: 'adaptive_core',
    label: 'Adaptive Core',
    decision_date: '2026-12-17',
    cutoff: 'not recorded in replay artifact',
    framing: 'weights at this decision apply to the following week',
  },
  provenance: { source: 'scripts/cpm_replay/out/cpm_replay_data.json', sha256: 'a'.repeat(64) },
  research_status: 'historical simulation; not live inference or investment advice',
  decision_status: 'recorded replay frame',
  inputs: unavailable(),
  allocation: recorded({ BTC: 0.334, ETH: 0.2935, USD: 0.3725 }),
  delta_from_prior_frame: recorded({ BTC: -0.0033, ETH: 0.0082, USD: -0.0049 }),
  seed_disagreement: {
    status: 'recorded',
    seed_count: 2,
    seed_ids: ['0', '1'],
    missing_seed_ids: [],
    per_asset: {
      BTC: { min: 0.2, max: 0.4, range: 0.2, mean: 0.3 },
      ETH: { min: 0.25, max: 0.35, range: 0.1, mean: 0.3 },
      USD: { min: 0.3, max: 0.5, range: 0.2, mean: 0.4 },
    },
  },
  policy_sensitivity: unavailable(),
  feature_attribution: unavailable(),
  costs: unavailable('Adaptive Core cost rule absent'),
};

test('valid recorded diagnostics parse without inventing missing evidence', () => {
  const parsed = parseRecordedDiagnostics(fixture);
  assert.ok(parsed);
  assert.equal(parsed.identity.label, DIAGNOSTIC_MODELS.adaptive_core);
  assert.equal(parsed.allocation.assets.USD, 0.3725);
  assert.equal(parsed.inputs.status, 'unavailable');
  assert.equal(parsed.seed_disagreement.seed_count, 2);
  assert.equal(parsed.decision_status, 'recorded replay frame');
});

test('diagnostics parser rejects malformed or non-finite evidence', () => {
  assert.equal(parseRecordedDiagnostics(null), null);
  assert.equal(parseRecordedDiagnostics({ ...fixture, schema: 'wrong' }), null);
  assert.equal(parseRecordedDiagnostics({ ...fixture, identity: { ...fixture.identity, model: 'price_only' } }), null);
  assert.equal(
    parseRecordedDiagnostics({
      ...fixture,
      allocation: recorded({ BTC: 0.5, ETH: Number.NaN, USD: 0.5 }),
    }),
    null,
  );
  assert.equal(
    parseRecordedDiagnostics({
      ...fixture,
      identity: { ...fixture.identity, model: 'ppo_macro_wf_early' },
      seed_disagreement: { ...fixture.seed_disagreement, per_asset: { BTC: { min: 0, max: 1, range: 1, mean: 0.5 } } },
    }),
    null,
  );
});

test('diagnostic formatting keeps unavailable values explicit', () => {
  assert.equal(formatDiagnosticWeight(0.334), '33.4%');
  assert.equal(formatDiagnosticWeight(undefined), '—');
  assert.equal(formatDiagnosticDelta(-0.0033), '−0.3 pts');
  assert.equal(formatDiagnosticDelta(0.0001), '0.0 pts');
  assert.equal(formatDiagnosticDelta(null), '—');
  assert.equal(diagnosticStatusLabel(unavailable()), 'Unavailable');
  assert.equal(diagnosticStatusLabel(recorded({})), 'Recorded');
});

test('diagnostics parser rejects render-unsafe fields and invalid seed/cost semantics', () => {
  const base = parseRecordedDiagnostics(fixture);
  assert.ok(base);
  assert.equal(
    parseRecordedDiagnostics({ ...fixture, decision_status: { bad: true } }),
    null,
  );
  assert.equal(
    parseRecordedDiagnostics({ ...fixture, identity: { ...fixture.identity, model: 'toString' } }),
    null,
  );
  assert.equal(
    parseRecordedDiagnostics({
      ...fixture,
      seed_disagreement: { ...fixture.seed_disagreement, missing_seed_ids: 'seed-1' },
    }),
    null,
  );
  assert.equal(
    parseRecordedDiagnostics({
      ...fixture,
      allocation: recorded({ BTC: 0.8, ETH: 0.8, USD: 0.0 }),
    }),
    null,
  );
  assert.equal(
    parseRecordedDiagnostics({
      ...fixture,
      seed_disagreement: {
        ...fixture.seed_disagreement,
        per_asset: { ...fixture.seed_disagreement.per_asset, BTC: { min: 0.4, max: 0.2, range: -0.2, mean: 0.3 } },
      },
    }),
    null,
  );
  assert.equal(
    parseRecordedDiagnostics({
      ...fixture,
      costs: { status: 'recorded', cost_bps: Number.NaN },
    }),
    null,
  );
});

test('diagnostics bundle requires both models aligned to its as_of date', () => {
  const macro = { ...fixture, identity: { ...fixture.identity, model: 'ppo_macro_wf_early', label: 'Macro Allocator' } };
  const bundle = {
    schema: DIAGNOSTICS_BUNDLE_SCHEMA,
    as_of: '2026-12-17',
    models: { adaptive_core: fixture, macro_allocator: macro },
  };
  const parsed = parseDiagnosticsBundle(bundle);
  assert.ok(parsed);
  assert.equal(parsed.models.macro_allocator.identity.model, 'ppo_macro_wf_early');
  assert.equal(diagnosticsForModel(parsed, 'adaptive_core', '2026-12-17').identity.label, 'Adaptive Core');
  assert.equal(diagnosticsForModel(parsed, 'adaptive_core', '2026-12-16'), null);
  assert.equal(diagnosticsForModel(parsed, 'missing', '2026-12-17'), null);
  assert.equal(
    parseDiagnosticsBundle({ ...bundle, as_of: '2026-12-16' }),
    null,
  );
  assert.equal(
    parseDiagnosticsBundle({
      ...bundle,
      models: { adaptive_core: fixture, macro_allocator: { ...macro, identity: fixture.identity } },
    }),
    null,
  );
});

test('historical diagnostics history resolves selected date with shared metadata', () => {
  const macro = { ...fixture, identity: { ...fixture.identity, model: 'ppo_macro_wf_early', label: 'Macro Allocator' } };
  const alloc = { status: 'recorded', assets: { BTC: 0.6, ETH: 0.3, USD: 0.1 } };
  const delta = { status: 'recorded', assets: { BTC: 0, ETH: 0, USD: 0 } };
  const seeds = {
    status: 'recorded',
    seed_count: 8,
    missing_seed_ids: [],
    per_asset: {
      BTC: { min: 0.6, max: 0.6, range: 0, mean: 0.6 },
      ETH: { min: 0.3, max: 0.3, range: 0, mean: 0.3 },
      USD: { min: 0.1, max: 0.1, range: 0, mean: 0.1 },
    },
  };
  const history = [
    { date: '2026-12-16', decision_status: 'static warmup policy, not an active model decision', allocation: alloc, delta, seed_disagreement: seeds },
    { date: '2026-12-17', decision_status: 'recorded replay frame', allocation: alloc, delta, seed_disagreement: seeds },
  ];
  const bundle = parseDiagnosticsBundle({
    schema: DIAGNOSTICS_BUNDLE_SCHEMA,
    as_of: '2026-12-17',
    models: {
      adaptive_core: { ...fixture, history },
      macro_allocator: { ...macro, history },
    },
  });
  assert.ok(bundle);
  const warmup = resolveRecordedDiagnostics(bundle, 'macro_allocator', '2026-12-16');
  assert.equal(warmup.identity.decision_date, '2026-12-16');
  assert.ok(warmup.decision_status.includes('warmup'));
  assert.equal(warmup.allocation.assets.BTC, 0.6);
  assert.equal(warmup.provenance.sha256, fixture.provenance.sha256);
  assert.equal(resolveRecordedDiagnostics(bundle, 'macro_allocator', '1900-01-01'), null);
  assert.equal(resolveRecordedDiagnostics(bundle, 'missing', '2026-12-17'), null);
  const bad = parseDiagnosticsBundle({
    schema: DIAGNOSTICS_BUNDLE_SCHEMA,
    as_of: '2026-12-17',
    models: {
      adaptive_core: { ...fixture, history: [history[0], history[0]] },
      macro_allocator: { ...macro, history },
    },
  });
  assert.equal(bad, null);
});

test('recorded M2 inputs metadata is accepted and validated', () => {
  const withInputs = {
    ...fixture,
    inputs: {
      status: 'recorded',
      cutoff: '2026-12-14T00:00:00+00:00',
      input_audit_status: 'pit-audited',
      input_fingerprint: 'sha256:fixture',
      input_available_at: '2026-12-14T00:00:00+00:00',
      input_captured_at: '2026-12-14T00:00:00+00:00',
    },
  };
  const parsed = parseRecordedDiagnostics(withInputs);
  assert.ok(parsed);
  assert.equal(parsed.inputs.input_audit_status, 'pit-audited');
  assert.equal(
    parseRecordedDiagnostics({ ...withInputs, inputs: { ...withInputs.inputs, cutoff: {} } }),
    null,
  );
});
