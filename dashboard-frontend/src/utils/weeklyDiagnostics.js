import { parseRecordedDiagnostics } from './recordedDiagnostics.js';

const object = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
const str = (v) => typeof v === 'string' && v.length > 0;

export const WEEKLY_DIAGNOSTICS_STATUSES = ['available', 'stale', 'unavailable'];

export function parseWeeklyDiagnostics(raw) {
  if (
    !object(raw) ||
    raw.source !== 'weekly_inference' ||
    raw.research_status !== 'paper_only' ||
    !str(raw.disclaimer) ||
    !WEEKLY_DIAGNOSTICS_STATUSES.includes(raw.status)
  ) {
    return null;
  }
  if (raw.status === 'unavailable') {
    if (raw.diagnostics !== null && raw.diagnostics !== undefined) return null;
    return { ...raw, diagnostics: null };
  }
  const diagnostics = parseRecordedDiagnostics(raw.diagnostics);
  if (!diagnostics || diagnostics.identity.model !== 'ppo_macro_wf_early') return null;
  if (!str(raw.run_id) || !str(raw.model_version)) return null;
  if (raw.status === 'stale' && !str(raw.stale_reason)) return null;
  return { ...raw, diagnostics };
}
