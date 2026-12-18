/**
 * Parser and formatting helpers for the M3 recorded-diagnostics artifact
 * (scripts/cpm_replay/build_recorded_diagnostics.py). Missing evidence stays
 * explicitly unavailable; callers must never fill it with invented values.
 */

export const DIAGNOSTICS_SCHEMA = 'panicradar.recorded-diagnostics.v1';
export const DIAGNOSTIC_ASSETS = ['BTC', 'ETH', 'USD'];
export const DIAGNOSTIC_MODELS = {
  ppo_macro_wf_early: 'Macro Allocator',
  adaptive_core: 'Adaptive Core',
};

const isObject = (value) => Boolean(value) && typeof value === 'object' && !Array.isArray(value);
const isFiniteNumber = (value) => typeof value === 'number' && Number.isFinite(value);
const isDate = (value) => typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value);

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
  const perAsset = {};
  for (const asset of DIAGNOSTIC_ASSETS) {
    const entry = section.per_asset[asset];
    if (!isObject(entry)) return null;
    for (const key of ['min', 'max', 'range', 'mean']) {
      if (!isFiniteNumber(entry[key])) return null;
    }
    perAsset[asset] = {
      min: entry.min,
      max: entry.max,
      range: entry.range,
      mean: entry.mean,
    };
  }
  if (!Array.isArray(section.seed_ids) || !isFiniteNumber(section.seed_count)) return null;
  return { ...section, per_asset: perAsset };
};

export const parseRecordedDiagnostics = (raw) => {
  if (!isObject(raw) || raw.schema !== DIAGNOSTICS_SCHEMA) return null;
  if (!isObject(raw.identity) || !isDate(raw.identity.decision_date)) return null;
  const { model, label } = raw.identity;
  if (!(model in DIAGNOSTIC_MODELS) || typeof label !== 'string') return null;
  if (!isObject(raw.provenance) || typeof raw.provenance.source !== 'string') return null;
  if (typeof raw.provenance.sha256 !== 'string' || raw.provenance.sha256.length < 16) return null;

  const allocation = parseAssetValues(raw.allocation, (value) => isFiniteNumber(value));
  if (!allocation) return null;
  const delta = parseAssetValues(raw.delta_from_prior_frame, isFiniteNumber);
  if (!delta) return null;
  const seedDisagreement = parseSeedDisagreement(raw.seed_disagreement);
  if (!seedDisagreement) return null;
  for (const key of ['inputs', 'costs', 'policy_sensitivity', 'feature_attribution']) {
    if (!validStatus(raw[key])) return null;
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
