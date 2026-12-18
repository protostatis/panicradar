/**
 * Parser and formatting helpers for the M3 recorded-diagnostics artifact
 * (scripts/cpm_replay/build_recorded_diagnostics.py). Missing evidence stays
 * explicitly unavailable; callers must never fill it with invented values.
 */

export const DIAGNOSTICS_SCHEMA = 'panicradar.recorded-diagnostics.v1';
export const DIAGNOSTICS_BUNDLE_SCHEMA = 'panicradar.portfolio_diagnostics_bundle.v1';
const BUNDLE_MODELS = { adaptive_core: 'adaptive_core', macro_allocator: 'ppo_macro_wf_early' };
export const DIAGNOSTIC_ASSETS = ['BTC', 'ETH', 'USD'];
export const DIAGNOSTIC_MODELS = {
  ppo_macro_wf_early: 'Macro Allocator',
  adaptive_core: 'Adaptive Core',
};

const isObject = (value) => Boolean(value) && typeof value === 'object' && !Array.isArray(value);
const isFiniteNumber = (value) => typeof value === 'number' && Number.isFinite(value);
const isDate = (value) => typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value);
const isString = (value) => typeof value === 'string';
const hasOwn = (object, key) => Object.prototype.hasOwnProperty.call(object, key);
const isWeight = (value) => isFiniteNumber(value) && value >= 0 && value <= 1;
const isStringArray = (value) => Array.isArray(value) && value.every(isString);

const validStatus = (section) =>
  isObject(section) &&
  ['recorded', 'partial', 'unavailable'].includes(section.status) &&
  (section.status === 'unavailable' ? typeof section.reason === 'string' : true);

const parseAssetValues = (section, validateValue) => {
  if (!validStatus(section)) return null;
  if (section.status === 'unavailable') return section;
  if (!isObject(section.assets)) return null;
  const assets = {};
  for (const asset of DIAGNOSTIC_ASSETS) {
    if (!(asset in section.assets) || !validateValue(section.assets[asset])) return null;
    assets[asset] = section.assets[asset];
  }
  return { ...section, assets };
};

const parseSeedDisagreement = (section) => {
  if (!validStatus(section)) return null;
  if (section.status === 'unavailable') return section;
  if (!isObject(section.per_asset)) return null;
  if (!Number.isInteger(section.seed_count) || section.seed_count < 1) return null;
  if (!isStringArray(section.seed_ids) || section.seed_ids.length !== section.seed_count) return null;
  const missing = section.missing_seed_ids ?? [];
  if (!isStringArray(missing)) return null;
  const perAsset = {};
  for (const asset of DIAGNOSTIC_ASSETS) {
    const entry = section.per_asset[asset];
    if (!isObject(entry)) return null;
    for (const key of ['min', 'max', 'range', 'mean']) {
      if (!isWeight(entry[key])) return null;
    }
    if (entry.min > entry.max || entry.range < -1e-9 || Math.abs(entry.range - (entry.max - entry.min)) > 1e-6) return null;
    if (entry.mean < entry.min - 1e-6 || entry.mean > entry.max + 1e-6) return null;
    perAsset[asset] = {
      min: entry.min,
      max: entry.max,
      range: entry.range,
      mean: entry.mean,
    };
  }
  return { ...section, missing_seed_ids: missing, per_asset: perAsset };
};

export const parseRecordedDiagnostics = (raw) => {
  if (!isObject(raw) || raw.schema !== DIAGNOSTICS_SCHEMA) return null;
  if (!isObject(raw.identity) || !isDate(raw.identity.decision_date)) return null;
  const { model, label } = raw.identity;
  if (!hasOwn(DIAGNOSTIC_MODELS, model) || !isString(label)) return null;
  if (!isString(raw.identity.cutoff) || !isString(raw.identity.framing)) return null;
  if (!isObject(raw.provenance) || !isString(raw.provenance.source)) return null;
  if (!isString(raw.provenance.sha256) || !/^[0-9a-f]{64}$/i.test(raw.provenance.sha256)) return null;
  if (!isString(raw.research_status) || !isString(raw.decision_status)) return null;

  const allocation = parseAssetValues(raw.allocation, isWeight);
  if (!allocation) return null;
  if (
    allocation.status !== 'unavailable' &&
    Math.abs(DIAGNOSTIC_ASSETS.reduce((sum, asset) => sum + allocation.assets[asset], 0) - 1) > 0.01
  ) {
    return null;
  }
  const delta = parseAssetValues(
    raw.delta_from_prior_frame,
    (value) => isFiniteNumber(value) && Math.abs(value) <= 1,
  );
  if (!delta) return null;
  const seedDisagreement = parseSeedDisagreement(raw.seed_disagreement);
  if (!seedDisagreement) return null;
  for (const key of ['inputs', 'costs', 'policy_sensitivity', 'feature_attribution']) {
    if (!validStatus(raw[key])) return null;
  }
  if (raw.costs.status !== 'unavailable') {
    if (!isFiniteNumber(raw.costs.cost_bps) || raw.costs.cost_bps < 0) return null;
    if (raw.costs.units !== undefined && !isString(raw.costs.units)) return null;
    if (raw.costs.scope !== undefined && !isString(raw.costs.scope)) return null;
  }
  return {
    ...raw,
    identity: { ...raw.identity, label: DIAGNOSTIC_MODELS[model] },
    allocation,
    delta_from_prior_frame: delta,
    seed_disagreement: seedDisagreement,
  };
};

export const formatDiagnosticWeight = (value) =>
  isFiniteNumber(value) ? `${(value * 100).toFixed(1)}%` : '—';

export const formatDiagnosticDelta = (value) => {
  if (!isFiniteNumber(value)) return '—';
  const points = value * 100;
  if (Math.abs(points) < 0.05) return '0.0 pts';
  return `${points > 0 ? '+' : '−'}${Math.abs(points).toFixed(1)} pts`;
};

export const diagnosticStatusLabel = (section) => {
  if (!isObject(section)) return 'Unavailable';
  if (section.status === 'recorded') return 'Recorded';
  if (section.status === 'partial') return 'Partial evidence';
  return 'Unavailable';
};

export const parseDiagnosticsBundle = (raw) => {
  if (!isObject(raw) || raw.schema !== DIAGNOSTICS_BUNDLE_SCHEMA) return null;
  if (!isDate(raw.as_of) || !isObject(raw.models)) return null;
  const models = {};
  for (const [slot, expectedModel] of Object.entries(BUNDLE_MODELS)) {
    const parsed = parseRecordedDiagnostics(raw.models[slot]);
    if (
      !parsed ||
      parsed.identity.model !== expectedModel ||
      parsed.identity.decision_date !== raw.as_of
    ) {
      return null;
    }
    models[slot] = parsed;
  }
  return { ...raw, models };
};

export const diagnosticsForModel = (bundle, modelId, decisionDate) => {
  if (!isObject(bundle?.models) || !hasOwn(bundle.models, modelId)) return null;
  const diagnostics = bundle.models[modelId];
  if (diagnostics.identity.decision_date !== decisionDate) return null;
  if (bundle.as_of !== decisionDate) return null;
  return diagnostics;
};
