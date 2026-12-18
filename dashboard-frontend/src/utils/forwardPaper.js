const object = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
const str = (v) => typeof v === 'string' && v.length > 0;
const finite = (v) => typeof v === 'number' && Number.isFinite(v);
const date = (v) => str(v) && !Number.isNaN(Date.parse(v));
const weights = (v) => object(v) && ['BTC', 'ETH', 'USD'].every((k) => finite(v[k]) && v[k] >= 0) && Math.abs(['BTC', 'ETH', 'USD'].reduce((s,k)=>s+v[k],0)-1) <= .01;

export function parseForwardPaper(raw) {
  if (!object(raw) || !['unavailable', 'empty', 'available'].includes(raw.status) || !object(raw.summary) || !Array.isArray(raw.decisions)) return null;
  const { decisions, summary } = raw;
  for (const key of ['decisions', 'pending', 'unavailable', 'realized']) if (!Number.isInteger(summary[key]) || summary[key] < 0) return null;
  if (summary.decisions !== decisions.length || !['pending', 'unavailable', 'realized'].every((k) => summary[k] === decisions.filter((d) => d?.status === k).length)) return null;
  if (raw.status === 'available' && !decisions.length || raw.status === 'empty' && decisions.length || raw.status === 'unavailable' && decisions.length) return null;
  for (const d of decisions) {
    if (!object(d) || !str(d.decision_id) || !date(d.published_at) || !date(d.input_cutoff) || !date(d.window_start) || !date(d.window_end) || !str(d.model_version) || !str(d.run_id) || !weights(d.weights) || !weights(d.benchmark) || (d.previous_weights !== null && !weights(d.previous_weights)) || !finite(d.cost_bps) || d.cost_bps < 0 || !str(d.cost_rule) || !['pending','unavailable','realized'].includes(d.status) || !Array.isArray(d.outcomes)) return null;
    if (!d.outcomes.every((e) => object(e) && str(e.event_id) && date(e.recorded_at) && str(e.status) && object(e.payload))) return null;
    if (d.status === 'realized' && (!object(d.current_outcome) || !finite(d.current_outcome.portfolio_net) || !finite(d.current_outcome.benchmark_return))) return null;
  }
  return raw;
}
export const formatForwardWeight = (value) => finite(value) ? `${(value * 100).toFixed(1)}%` : '—';
export const formatForwardNumber = (value) => finite(value) ? value.toFixed(2) : '—';
