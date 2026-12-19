import test from 'node:test';
import assert from 'node:assert/strict';
import {
  buildComparisonSeries,
  computeSeriesStats,
  formatModelMoney,
  formatModelPercent,
  formatModelSharpe,
  formatWeightDelta,
  formatWeightPercent,
  frameChanges,
  modelWindowLabel,
  parsePortfolioModels,
  PORTFOLIO_MODELS_SCHEMA,
  rebaseSeries,
} from './portfolioModels.js';

const metrics = {
  final_value: 101697.8,
  cagr_pct: 54.7,
  sharpe: 1.06,
  max_drawdown_pct: -66.4,
};

const frames = [
  { date: '2026-12-03', weights: [0.6, 0.3, 0.1], equity: 1000 },
  { date: '2026-12-10', weights: [0.4, 0.4, 0.2], equity: 1100 },
  { date: '2026-12-17', weights: [0.334, 0.2935, 0.3725], equity: 1210 },
];

const benchmarkFrames = [
  { date: '2026-12-03', equity: 1000 },
  { date: '2026-12-10', equity: 1050 },
  { date: '2026-12-17', equity: 1100 },
];

const catalog = {
  schema: PORTFOLIO_MODELS_SCHEMA,
  as_of: '2026-12-17',
  replay_url: '/portfolio/replay',
  paper_url: '/replay/algorithms.html',
  disclaimer: 'Research only.',
  provenance: { source: 'x.json', source_sha256: null, generator: 'test' },
  models: [
    {
      id: 'macro_allocator',
      variant: 'ppo_macro_wf_early',
      label: 'Macro Allocator',
      method: 'Macro-conditioned learned policy (PPO), yearly walk-forward',
      status: 'owner_override_experimental_paper',
      status_label: 'Owner-promoted experimental paper · gates not passed',
      promotion: {
        decision: 'owner_override_experimental_paper',
        approved_at: '2026-12-19',
        gate_decision: 'do_not_promote',
        scope: 'Experimental paper positioning only.',
        rationale: 'Owner risk acceptance.',
        operational_activation: 'disabled',
      },
      gates: 'Research gate report remains do_not_promote.',
      ensemble: 'Action ensemble',
      cost_treatment: '10 bps per unit L1 turnover',
      metrics,
      active_metrics: { ...metrics, final_value: 14663.16 },
      window: {
        start: '2026-12-03',
        end: '2026-12-17',
        warmup_end: '2026-12-03',
        active_start: '2026-12-10',
      },
      frames,
    },
    {
      id: 'adaptive_core',
      variant: 'cpm_ga_lstm',
      label: 'Adaptive Core',
      method: 'CPM weekly walk-forward GA-LSTM allocator',
      status_label: 'Research backtest',
      ensemble: '8-seed mean',
      cost_treatment: 'No explicit cost',
      metrics,
      window: { start: '2026-12-03', end: '2026-12-17' },
      frames,
    },
  ],
  benchmarks: [
    {
      id: 'static',
      label: 'Fixed Mix 60/30/10',
      metrics,
      frames: benchmarkFrames,
    },
  ],
};

test('valid catalog is accepted and normalized', () => {
  const parsed = parsePortfolioModels(catalog);
  assert.ok(parsed);
  assert.equal(parsed.models.length, 2);
  assert.equal(parsed.models[0].metrics.final_value, 101697.8);
  assert.equal(parsed.models[0].promotion.gate_decision, 'do_not_promote');
  assert.equal(parsed.models[0].promotion.operational_activation, 'disabled');
  assert.equal(parsed.models[0].frames.length, 3);
  assert.equal(parsed.benchmarks[0].frames.length, 3);
});

test('catalog rejects wrong schema, wrong variants, missing or non-finite values', () => {
  assert.equal(parsePortfolioModels({ ...catalog, schema: 'other' }), null);
  assert.equal(parsePortfolioModels({ ...catalog, models: [] }), null);
  assert.equal(parsePortfolioModels(null), null);
  assert.equal(
    parsePortfolioModels({
      ...catalog,
      models: [{ ...catalog.models[0], variant: 'ppo_v0' }],
    }),
    null,
  );
  assert.equal(
    parsePortfolioModels({
      ...catalog,
      models: [{ ...catalog.models[0], active_metrics: null }],
    }),
    null,
  );
  assert.equal(
    parsePortfolioModels({
      ...catalog,
      models: [{ ...catalog.models[1], frames: [{ ...frames[0], equity: Number.NaN }, frames[1]] }],
    }),
    null,
  );
  assert.equal(
    parsePortfolioModels({
      ...catalog,
      models: [{ ...catalog.models[1], frames: [frames[0], { ...frames[1], weights: [0.5, 0.5, 0.5] }] }],
    }),
    null,
  );
  assert.equal(
    parsePortfolioModels({
      ...catalog,
      benchmarks: [{ ...catalog.benchmarks[0], frames: [{ date: '2026-12-03', equity: 1000 }] }],
    }).benchmarks.length,
    0,
  );
});

test('misaligned Fixed Mix coverage is dropped instead of compared against full stats', () => {
  const parsed = parsePortfolioModels({
    ...catalog,
    benchmarks: [
      {
        ...catalog.benchmarks[0],
        frames: benchmarkFrames.slice(0, 2),
      },
    ],
  });
  assert.ok(parsed);
  assert.equal(parsed.models.length, 2);
  assert.equal(parsed.benchmarks.length, 0);
});

test('model formatting never turns missing values into zeroes', () => {
  assert.equal(formatModelMoney(101697.8), '$101,698');
  assert.equal(formatModelMoney(undefined), '—');
  assert.equal(formatModelPercent(-66.4), '-66.4%');
  assert.equal(formatModelPercent(null), '—');
  assert.equal(formatModelSharpe(1.06), '1.06');
  assert.equal(formatModelSharpe('n/a'), '—');
  assert.equal(formatWeightPercent(0.334), '33.4%');
  assert.equal(formatWeightDelta(0.034), '+3.4 pts');
  assert.equal(formatWeightDelta(-0.0001), '0.0 pts');
  assert.equal(formatWeightDelta(undefined), '—');
  assert.equal(
    modelWindowLabel(catalog.models[0]),
    '2026-12-03 → 2026-12-17 · warmup through 2026-12-03 · active from 2026-12-10',
  );
});

test('series stats, rebasing, changes, and comparison align dates', () => {
  assert.equal(computeSeriesStats([1000]), null);
  const stats = computeSeriesStats([1000, 1100, 990]);
  assert.equal(stats.final_value, 990);
  assert.ok(Math.abs(stats.max_drawdown_pct - -10) < 1e-9);
  assert.deepEqual(rebaseSeries([2000, 2200]), [1000, 1100]);
  assert.equal(rebaseSeries([]), null);
  const changes = frameChanges(frames);
  assert.equal(changes.length, 2);
  assert.equal(changes[0].date, '2026-12-17');
  assert.match(formatWeightDelta(changes[0].deltas[0]), /−/);
  const full = buildComparisonSeries(catalog.models[0], catalog.benchmarks[0], 'full');
  assert.equal(full.length, 3);
  assert.equal(full[0].model, 1000);
  assert.equal(full[0].benchmark, 1000);
  const active = buildComparisonSeries(catalog.models[0], catalog.benchmarks[0], 'active');
  assert.equal(active.length, 2);
  assert.equal(active[0].date, '2026-12-10');
  assert.equal(active[0].model, 1000);
  assert.equal(active[0].benchmark, 1000);
});
